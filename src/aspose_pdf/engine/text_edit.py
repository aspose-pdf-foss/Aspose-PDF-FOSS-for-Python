"""Small content-stream text editing helpers.

The functions here intentionally edit only straightforward PDF text-showing
operands. They are a conservative base for public replace/redact APIs and avoid
guessing at layout, shaping, or font-specific CMap rewrites.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from aspose_pdf.exceptions import FontEmbeddingException, PdfValidationException
from aspose_pdf.load_limits import PdfLoadLimits, _coerce_limits, _LoadBudget

# A shaped glyph is spliceable into the run's own font only when its advance
# matches the CIDFont's /W width and it carries no GPOS offset, i.e. shaping was
# pure substitution/reordering. Anything with kerning or mark positioning falls
# through to the author branch. Tolerance is in em units (/W has 1/1000 em steps).
_RESHAPE_EPS = 2e-3

_WHITESPACE = b" \t\n\r\x0c"
_DELIMITERS = b"()<>[]{}/%"
_LINE_SHOW_OPS = {"'", '"'}

_ID_MATRIX = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

# Geometric run-joining thresholds, as fractions of the current font size.
# A positioning operator (Td/TD/Tm/T*) continues the current run when the new
# position stays on the same baseline and the horizontal gap from the pen is
# small; a word-sized gap contributes a synthetic space to the logical string.
_JOIN_BASELINE_TOL = 0.05
_JOIN_MIN_GAP = -0.10
_JOIN_MAX_GAP = 1.0
_JOIN_SPACE_GAP = 0.18

# Operators that may appear between two text-showing operators without breaking
# the logical text run: they change neither the font, the spacing/scale, nor the
# pen position. A run interrupted by anything else (positioning, font, CTM or
# graphics-state save/restore) starts a fresh run.
_NEUTRAL_OPS = frozenset(
    {
        # colour selection
        "g", "G", "rg", "RG", "k", "K", "cs", "CS", "sc", "scn", "SC", "SCN",
        # non-text graphics state (no effect on glyph metrics or pen position)
        "gs", "ri", "i", "j", "J", "M", "d", "w", "Tr",
        # marked content (positionally neutral; common in tagged PDFs)
        "BMC", "BDC", "EMC", "DP", "MP",
        # dict delimiters of a BDC/DP property list
        "<<", ">>",
    }
)


def _resolve_load_budget(
    limits: PdfLoadLimits | None,
    budget: _LoadBudget | None,
) -> _LoadBudget:
    """Return a validated budget for one content-processing operation."""
    if budget is None:
        return _LoadBudget(_coerce_limits(limits))
    if not isinstance(budget, _LoadBudget):
        raise TypeError("budget must be a _LoadBudget instance or None")
    if limits is not None and limits != budget.limits:
        raise ValueError("limits must match budget.limits")
    return budget


def _check_container_append(
    collection: list,
    budget: _LoadBudget,
    context: str,
) -> None:
    budget.check(
        len(collection) + 1,
        "max_container_items",
        context,
    )


def _append_checked(
    collection: list,
    value: Any,
    budget: _LoadBudget,
    context: str,
) -> None:
    _check_container_append(collection, budget, context)
    collection.append(value)


@dataclass(frozen=True)
class _Token:
    kind: str
    value: Any
    start: int
    end: int
    style: str = ""


class CidTextCodec:
    """Code codec for a composite (Type0) font's show strings.

    Built from the font's ToUnicode CMap, which maps the character codes that
    appear in show strings directly to Unicode -- so matching does not depend
    on the font's ``Encoding`` (Identity-H, a named CMap, an embedded CMap or
    Identity-V all work as long as a usable ToUnicode is present). Decoding
    yields one *unit* per code, so matched units can be spliced out of the raw
    operand byte-for-byte without re-encoding the untouched codes. Encoding
    (for replacement text) uses the reverse mapping and fails softly when a
    character has no known code.

    Code length comes from the font's codespaces, valid codes, and text-map
    keys. A single fixed length tokenizes by chunks; a mixed-length encoding
    uses codespace-aware or greedy longest-code matching. Either way the units
    partition the operand exactly, so untouched bytes are re-emitted verbatim.
    """

    def __init__(
        self,
        code_to_text: Mapping[bytes, str],
        *,
        codespaces: Iterable[tuple[bytes, bytes]] | None = None,
        valid_codes: Mapping[bytes, Any] | Iterable[bytes] | None = None,
        opaque_unknown: bool = False,
        budget: _LoadBudget | None = None,
    ) -> None:
        if budget is not None:
            budget.check(
                len(code_to_text),
                "max_container_items",
                "text edit CID codec mappings",
            )
        self.code_to_text = (
            code_to_text
            if b"" not in code_to_text
            else {code: text for code, text in code_to_text.items() if code}
        )
        parsed_spaces: list[tuple[bytes, bytes]] = []
        for low, high in codespaces or ():
            if low and len(low) == len(high) and low <= high:
                parsed_spaces.append((bytes(low), bytes(high)))
        self._codespaces = tuple(parsed_spaces)
        if valid_codes is None or isinstance(valid_codes, Mapping):
            self._valid_codes = valid_codes
        else:
            self._valid_codes = frozenset(valid_codes)
        self._opaque_unknown = bool(opaque_unknown)
        lengths = {len(code) for code in self.code_to_text}
        lengths.update(len(low) for low, _high in self._codespaces)
        if self._valid_codes is not None:
            lengths.update(len(code) for code in self._valid_codes)
        self._code_lengths = sorted(lengths, reverse=True) or [2]
        self._min_len = self._code_lengths[-1]
        self._reverse: dict[str, bytes] = {}
        ambiguous: set[str] = set()
        self._max_reverse_len = 1
        for code, text in self.code_to_text.items():
            if self._codespaces and not any(
                len(code) == len(low) and low <= code <= high
                for low, high in self._codespaces
            ):
                continue
            if self._valid_codes is not None and code not in self._valid_codes:
                continue
            if not text or text in ambiguous:
                continue
            previous = self._reverse.get(text)
            if previous is not None and previous != code:
                del self._reverse[text]
                ambiguous.add(text)
                continue
            self._reverse[text] = code
            self._max_reverse_len = max(self._max_reverse_len, len(text))
        if budget is not None:
            budget.check(
                len(self._reverse),
                "max_container_items",
                "text edit CID reverse mappings",
            )

    def decode_units(
        self,
        raw: bytes,
        *,
        budget: _LoadBudget | None = None,
    ) -> list[tuple[int, int, str | None]]:
        """Split *raw* into ``(offset, length, text)`` units, one per code.

        By default an unmapped code decodes to U+FFFD and keeps its bytes when
        rebuilt. With ``opaque_unknown=True`` it decodes to ``None`` so the
        editor treats it as an unmatchable barrier. A trailing partial code is
        always kept as an unmapped unit.
        """
        units: list[tuple[int, int, str | None]] = []
        i = 0
        n = len(raw)
        unknown = None if self._opaque_unknown else "�"

        def decoded_text(code: bytes | None) -> str | None:
            if code is None:
                return unknown
            if self._valid_codes is not None and code not in self._valid_codes:
                return unknown
            return self.code_to_text.get(code, unknown)

        if self._codespaces:
            spaces_by_length: dict[int, list[tuple[int, int]]] = {}
            for low, high in self._codespaces:
                spaces_by_length.setdefault(len(low), []).append(
                    (int.from_bytes(low, "big"), int.from_bytes(high, "big"))
                )
            lengths = sorted(spaces_by_length)
            while i < n:
                matched: bytes | None = None
                for length in lengths:
                    if i + length > n:
                        continue
                    candidate = raw[i : i + length]
                    value = int.from_bytes(candidate, "big")
                    if any(
                        low <= value <= high
                        for low, high in spaces_by_length[length]
                    ):
                        matched = candidate
                        break
                take = len(matched) if matched is not None else 1
                text = decoded_text(matched)
                unit = (i, take, text)
                if budget is None:
                    units.append(unit)
                else:
                    _append_checked(
                        units,
                        unit,
                        budget,
                        "text edit decoded CID units",
                    )
                i += take
            return units
        if len(self._code_lengths) == 1:
            # Uniform code length: fixed-size chunks (e.g. Identity-H's two
            # bytes). A trailing partial code keeps its bytes as one unit.
            step = self._code_lengths[0]
            while i < n:
                take = min(step, n - i)
                unit = (i, take, decoded_text(raw[i : i + take]))
                if budget is None:
                    units.append(unit)
                else:
                    _append_checked(
                        units,
                        unit,
                        budget,
                        "text edit decoded CID units",
                    )
                i += take
            return units
        # Mixed-length codespace: greedily match the longest known code at each
        # position; an unknown prefix consumes the shortest code length. The
        # units still partition the operand exactly, so a splice re-emits
        # untouched bytes verbatim regardless of how they were grouped.
        while i < n:
            for length in self._code_lengths:
                if i + length <= n:
                    code = raw[i : i + length]
                    text = self.code_to_text.get(code)
                    if self._valid_codes is not None and code not in self._valid_codes:
                        text = None
                    if text is not None:
                        unit = (i, length, text)
                        if budget is None:
                            units.append(unit)
                        else:
                            _append_checked(
                                units,
                                unit,
                                budget,
                                "text edit decoded CID units",
                            )
                        i += length
                        break
            else:
                take = min(self._min_len, n - i)
                unit = (i, take, unknown)
                if budget is None:
                    units.append(unit)
                else:
                    _append_checked(
                        units,
                        unit,
                        budget,
                        "text edit decoded CID units",
                    )
                i += take
        return units

    def encode(self, text: str) -> bytes | None:
        """Encode *text* as code bytes, or None if any part is unmappable.

        Greedy longest-match against the reverse ToUnicode map, so multi-char
        targets (ligature codes) are usable as well.
        """
        out = bytearray()
        i = 0
        n = len(text)
        while i < n:
            for length in range(min(self._max_reverse_len, n - i), 0, -1):
                code = self._reverse.get(text[i : i + length])
                if code is not None:
                    out += code
                    i += length
                    break
            else:
                return None
        return bytes(out)


@lru_cache(maxsize=16)
def _cached_predefined_codec(name: str) -> CidTextCodec:
    from .predefined_cmaps import _resolve_cached

    predefined = _resolve_cached(name)
    if predefined is None:
        raise RuntimeError(f"Unknown bundled predefined CMap: {name}")
    return CidTextCodec(
        predefined.code_to_text,
        codespaces=predefined.codespaces,
        valid_codes=predefined.code_to_cid,
        opaque_unknown=True,
    )


def predefined_cmap_codec(
    predefined: Any,
    *,
    budget: _LoadBudget | None = None,
) -> CidTextCodec:
    """Return the shared immutable codec for a resolved predefined CMap."""
    if budget is not None:
        budget.check(
            len(predefined.code_to_text),
            "max_container_items",
            "text edit predefined CMap mappings",
        )
    codec = _cached_predefined_codec(predefined.name)
    if budget is not None:
        budget.check(
            len(codec._reverse),
            "max_container_items",
            "text edit predefined CMap reverse mappings",
        )
    return codec


_OPAQUE_COMPOSITE_CODEC = CidTextCodec(
    {},
    codespaces=((b"\x00", b"\xff"),),
    opaque_unknown=True,
)


def opaque_composite_codec() -> CidTextCodec:
    """Return the codec used to skip unresolved composite-font operands."""
    return _OPAQUE_COMPOSITE_CODEC


# ---------------------------------------------------------------------------
# Geometric show-run walker
# ---------------------------------------------------------------------------


def _mat_mul(m: tuple, n: tuple) -> tuple:
    """Compose affines: apply *m* then *n* (PDF row-vector convention)."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (
        a * A + b * C,
        a * B + b * D,
        c * A + d * C,
        c * B + d * D,
        e * A + f * C + E,
        e * B + f * D + F,
    )


def _linear_close(m: tuple, n: tuple) -> bool:
    """Whether two matrices share the same rotation/scale part."""
    return all(abs(m[i] - n[i]) <= 1e-6 * max(1.0, abs(m[i])) for i in range(4))


def _text_delta(origin: tuple, m: tuple) -> tuple[float, float] | None:
    """Translation of *m* relative to *origin*, in origin's text space."""
    if not _linear_close(origin, m):
        return None
    a, b, c, d = origin[:4]
    det = a * d - b * c
    if abs(det) < 1e-12:
        return None
    dx = m[4] - origin[4]
    dy = m[5] - origin[5]
    return ((dx * d - dy * c) / det, (dy * a - dx * b) / det)


@dataclass
class _RunSegment:
    """One string operand (or a synthesized inter-operator gap) of a run."""

    token: _Token | None  # None for a synthesized gap
    codec: CidTextCodec | None
    metric: Any  # duck-typed: width_of / ascent / descent / code_to_text
    size: float
    char_spacing: float
    word_spacing: float
    h_scale: float
    rise: float
    pen: tuple[float, float] | None  # text-space offset from the run origin
    gap_text: str = ""  # synthesized logical text ("" or " ")
    gap_width: float = 0.0  # text-space width of the synthesized gap
    font_name: str | None = None  # the /Tf resource name in force
    rendering_mode: int = 0  # PDF text rendering mode (0=visible, 3=invisible)


@dataclass
class _Run:
    """A logical text run: show operands joined into one matchable string."""

    segments: list[_RunSegment]
    origin_trm: tuple | None  # tm x ctm at the run start, if trackable
    geometry_ok: bool  # per-segment pens and advances are trustworthy


def _code_to_cid(metric: Any, code: bytes) -> int | None:
    """Resolve a composite show-string code to its CID (duck-typed metric)."""
    fn = getattr(metric, "code_to_cid", None)
    if fn is not None:
        return fn(code)
    if len(code) == 2:  # identity: the two-byte code is the CID
        return int.from_bytes(code, "big")
    return None  # a truncated/odd-length identity code is untrackable


def _string_advance(
    raw: bytes,
    codec: CidTextCodec | None,
    metric: Any,
    size: float,
    char_spacing: float,
    word_spacing: float,
    h_scale: float,
    *,
    budget: _LoadBudget | None = None,
) -> float | None:
    """Advance of a show string along the font's writing axis, or None.

    For composite fonts the string is tokenized through *codec* (codes may be
    one or more bytes); each CID's horizontal advance comes from ``/W`` and a
    vertical font uses its CID-specific ``/W2`` or ``/DW2`` displacement. The
    returned scalar is the horizontal displacement or the amount subtracted
    from vertical text-space y, so the sign of an unusual positive ``w1y`` is
    preserved.
    """
    if metric is None:
        return None
    total = 0.0
    if codec is not None:
        vertical = bool(getattr(metric, "vertical", False))
        for off, length, _text in codec.decode_units(raw, budget=budget):
            cid = _code_to_cid(metric, raw[off : off + length])
            if cid is None:
                return None
            if vertical:
                metric_fn = getattr(metric, "vertical_metrics_of", None)
                w1y = metric_fn(cid)[0] if metric_fn is not None else -1000.0
                extra = char_spacing
                if length == 1 and raw[off : off + length] == b" ":
                    extra += word_spacing
                total -= w1y / 1000.0 * size + extra
                continue
            glyph = metric.width_of(cid) / 1000.0 * size
            # Word spacing applies only to single-byte code 32, never to
            # multi-byte codes (PDF 32000-1, 9.3.3).
            extra = char_spacing
            if length == 1 and raw[off : off + length] == b" ":
                extra += word_spacing
            total += (glyph + extra) * h_scale
        return total
    if raw.startswith(b"\xfe\xff"):
        return None  # UTF-16BE operand -> byte codes are not glyph codes
    for code in raw:
        glyph = metric.width_of(code) / 1000.0 * size
        extra = char_spacing + (word_spacing if code == 32 else 0.0)
        total += (glyph + extra) * h_scale
    return total


def _walk_show_runs(
    tokens: list[_Token],
    *,
    codec_for_name: Callable[[str | None], CidTextCodec | None] | None = None,
    metric_for_name: Callable[[str], Any] | None = None,
    base_ctm: tuple = _ID_MATRIX,
    on_xobject: Callable[[int, str, tuple], None] | None = None,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> list[_Run]:
    """Walk a content stream and group show operands into logical runs.

    A run is a maximal sequence of show operands whose text reads as one
    string. Besides positionally-neutral operators, the following keep a run
    open: ``Tf``/``Tc``/``Tw``/``Tz``/``TL`` (the pen does not move), the
    line-moving show operators ``'``/``"``, and -- when advance widths are
    available from *metric_for_name* -- positioning operators (``Td``, ``TD``,
    ``Tm``, ``T*``) whose target stays on the same baseline within a small
    horizontal gap of the tracked pen; a word-sized gap synthesizes a space
    segment. Without metrics the pen is untrackable, so positioning operators
    break runs exactly as before.

    For composite fonts the segment codec falls back to one derived from the
    metric's ``code_to_text`` map, keeping editor and locator matching
    identical by construction.
    """
    active_budget = _resolve_load_budget(limits, budget)
    active_budget.check(
        len(tokens),
        "max_container_items",
        "text edit input tokens",
    )
    runs: list[_Run] = []

    ctm = base_ctm
    gstack: list[tuple] = []
    tm = tlm = _ID_MATRIX
    tm_valid = True
    metric: Any = None
    codec: CidTextCodec | None = None
    font_name: str | None = None
    size = 0.0
    char_spacing = 0.0
    word_spacing = 0.0
    h_scale = 1.0
    leading = 0.0
    rise = 0.0
    rendering_mode = 0  # PDF text rendering mode (0=visible, 3=invisible)

    cur: list[_RunSegment] = []
    origin_tm: tuple | None = None
    origin_trm: tuple | None = None
    geom_ok = False
    broke = True

    def close_run() -> None:
        nonlocal cur
        if cur:
            _append_checked(
                runs,
                _Run(cur, origin_trm, geom_ok),
                active_budget,
                "text edit show runs",
            )
            cur = []

    def start_run() -> None:
        nonlocal origin_tm, origin_trm, geom_ok
        close_run()
        origin_tm = tm if tm_valid else None
        origin_trm = _mat_mul(tm, ctm) if tm_valid else None
        geom_ok = tm_valid

    def add_string(tok: _Token) -> None:
        nonlocal broke, geom_ok, tm, tm_valid
        if broke:
            start_run()
            broke = False
        pen = (
            _text_delta(origin_tm, tm)
            if origin_tm is not None and tm_valid
            else None
        )
        if pen is None:
            geom_ok = False
        _append_checked(
            cur,
            _RunSegment(
                tok, codec, metric, size, char_spacing, word_spacing,
                h_scale, rise, pen, font_name=font_name,
                rendering_mode=rendering_mode,
            ),
            active_budget,
            "text edit run segments",
        )
        advance = _string_advance(
            tok.value,
            codec,
            metric,
            size,
            char_spacing,
            word_spacing,
            h_scale,
            budget=active_budget,
        )
        if advance is None:
            geom_ok = False
            tm_valid = False
        elif bool(getattr(metric, "vertical", False)):
            tm = _mat_mul((1.0, 0.0, 0.0, 1.0, 0.0, -advance), tm)
        else:
            tm = _mat_mul((1.0, 0.0, 0.0, 1.0, advance, 0.0), tm)

    def add_kern(value: float) -> None:
        nonlocal tm
        if bool(getattr(metric, "vertical", False)):
            # TJ numbers are subtracted from the vertical text coordinate, so a
            # positive value moves the following glyph farther down the column.
            tm = _mat_mul((1.0, 0.0, 0.0, 1.0, 0.0, -value / 1000.0 * size), tm)
        else:
            tm = _mat_mul(
                (1.0, 0.0, 0.0, 1.0, -value / 1000.0 * size * h_scale, 0.0), tm
            )

    def move_text_position(new_tm: tuple, new_tlm: tuple) -> None:
        """Apply a positioning operator, joining the run when it continues."""
        nonlocal tm, tlm, tm_valid, broke
        joined = False
        # Same-baseline positional joining is a horizontal heuristic; for
        # vertical fonts a positioning operator conservatively breaks the run.
        vertical = bool(getattr(metric, "vertical", False))
        if not vertical and cur and not broke and tm_valid and origin_tm is not None and size > 0:
            pen_end = _text_delta(origin_tm, tm)
            pen_new = _text_delta(origin_tm, new_tm)
            if pen_end is not None and pen_new is not None:
                dy = pen_new[1] - pen_end[1]
                gap = pen_new[0] - pen_end[0]
                if (
                    abs(dy) <= _JOIN_BASELINE_TOL * size
                    and _JOIN_MIN_GAP * size <= gap <= _JOIN_MAX_GAP * size
                ):
                    joined = True
                    if gap >= _JOIN_SPACE_GAP * size:
                        _append_checked(
                            cur,
                            _RunSegment(
                                None, codec, metric, size, char_spacing,
                                word_spacing, h_scale, rise, pen_end,
                                gap_text=" ", gap_width=gap,
                            ),
                            active_budget,
                            "text edit run segments",
                        )
        tm, tlm = new_tm, new_tlm
        tm_valid = True
        if not joined:
            broke = True

    def resolve_font(name: str | None) -> None:
        nonlocal metric, codec, font_name
        font_name = name
        metric = metric_for_name(name) if metric_for_name and name else None
        codec = codec_for_name(name) if codec_for_name else None
        if codec is None and metric is not None:
            codec = getattr(metric, "codec", None)
        if codec is None and metric is not None:
            code_to_text = getattr(metric, "code_to_text", None)
            if code_to_text:
                codec = CidTextCodec(code_to_text)

    operands: list[tuple] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        kind = tok.kind
        if kind == "string":
            _append_checked(
                operands,
                ("str", tok),
                active_budget,
                "text edit operator operands",
            )
            i += 1
            continue
        if kind == "name":
            _append_checked(
                operands,
                ("name", tok.value.lstrip("/")),
                active_budget,
                "text edit operator operands",
            )
            i += 1
            continue
        if kind == "array_start":
            arr: list = []
            i += 1
            while i < n and tokens[i].kind != "array_end":
                inner = tokens[i]
                if inner.kind == "string":
                    _append_checked(
                        arr,
                        inner,
                        active_budget,
                        "text edit TJ array items",
                    )
                elif inner.kind == "word" and _is_number_word(inner.value):
                    _append_checked(
                        arr,
                        float(inner.value),
                        active_budget,
                        "text edit TJ array items",
                    )
                i += 1
            i += 1  # skip array_end
            _append_checked(
                operands,
                ("arr", arr),
                active_budget,
                "text edit operator operands",
            )
            continue
        if kind == "array_end":
            i += 1
            continue
        if kind != "word":
            i += 1
            continue

        value = tok.value
        if _is_number_word(value):
            _append_checked(
                operands,
                ("num", float(value)),
                active_budget,
                "text edit operator operands",
            )
            i += 1
            continue

        if value == "Tj":
            seg = _last_operand(operands, "str")
            if seg is not None:
                add_string(seg)
        elif value == "TJ":
            arr = _last_operand(operands, "arr")
            if arr is not None:
                for item in arr:
                    if isinstance(item, _Token):
                        add_string(item)
                    else:
                        add_kern(item)
        elif value in _LINE_SHOW_OPS:
            # Line-moving show operators extend the current run (phrases may
            # span line breaks); the pen moves to the next line first.
            if value == '"':
                nums = [v for k, v in operands if k == "num"]
                if len(nums) >= 2:
                    word_spacing, char_spacing = nums[0], nums[1]
            tlm = _mat_mul((1.0, 0.0, 0.0, 1.0, 0.0, -leading), tlm)
            tm = tlm
            tm_valid = True
            seg = _last_operand(operands, "str")
            if seg is not None:
                add_string(seg)
        elif value == "Tf":
            name = _last_operand(operands, "name")
            nums = [v for k, v in operands if k == "num"]
            if nums:
                size = nums[-1]
            resolve_font(name)
            # The pen does not move: the run continues across a font change.
        elif value == "Tc":
            nums = [v for k, v in operands if k == "num"]
            if nums:
                char_spacing = nums[-1]
        elif value == "Tw":
            nums = [v for k, v in operands if k == "num"]
            if nums:
                word_spacing = nums[-1]
        elif value == "Tz":
            nums = [v for k, v in operands if k == "num"]
            if nums:
                h_scale = nums[-1] / 100.0
        elif value == "TL":
            nums = [v for k, v in operands if k == "num"]
            if nums:
                leading = nums[-1]
        elif value in ("Td", "TD"):
            nums = [v for k, v in operands if k == "num"]
            if len(nums) >= 2:
                tx, ty = nums[-2], nums[-1]
                if value == "TD":
                    leading = -ty
                new_tlm = _mat_mul((1.0, 0.0, 0.0, 1.0, tx, ty), tlm)
                move_text_position(new_tlm, new_tlm)
            else:
                broke = True
        elif value == "Tm":
            nums = [v for k, v in operands if k == "num"]
            if len(nums) >= 6:
                new = tuple(nums[-6:])
                move_text_position(new, new)
            else:
                broke = True
        elif value == "T*":
            new_tlm = _mat_mul((1.0, 0.0, 0.0, 1.0, 0.0, -leading), tlm)
            move_text_position(new_tlm, new_tlm)
        elif value == "BT":
            tm = tlm = _ID_MATRIX
            tm_valid = True
            broke = True
        elif value == "ET":
            broke = True
        elif value == "q":
            stack_size = len(gstack) + 1
            active_budget.check(
                stack_size,
                "max_nesting_depth",
                "text edit graphics state depth",
            )
            _append_checked(
                gstack,
                (
                    ctm, metric, codec, size, char_spacing, word_spacing,
                    h_scale, leading, rise, rendering_mode,
                ),
                active_budget,
                "text edit graphics state stack items",
            )
            broke = True
        elif value == "Q":
            if gstack:
                (
                    ctm, metric, codec, size, char_spacing, word_spacing,
                    h_scale, leading, rise, rendering_mode,
                ) = gstack.pop()
            broke = True
        elif value == "cm":
            nums = [v for k, v in operands if k == "num"]
            if len(nums) >= 6:
                ctm = _mat_mul(tuple(nums[-6:]), ctm)
            broke = True
        elif value == "Tr":
            nums = [v for k, v in operands if k == "num"]
            if nums:
                rendering_mode = int(nums[-1])
            else:
                rendering_mode = 0
            broke = True
        elif value == "Ts":
            nums = [v for k, v in operands if k == "num"]
            if nums:
                rise = nums[-1]
            broke = True
        elif value == "Do" and on_xobject is not None:
            name = _last_operand(operands, "name")
            if name is not None:
                on_xobject(tok.end, name, ctm)
            broke = True
        elif value in _NEUTRAL_OPS:
            pass  # keeps the current run open
        else:
            broke = True

        operands = []
        i += 1

    close_run()
    return runs


def _last_operand(operands: list[tuple], kind: str):
    for entry_kind, entry_value in reversed(operands):
        if entry_kind == kind:
            return entry_value
    return None


def replace_text_in_content(
    content: bytes,
    search: str | re.Pattern[str],
    replacement: str,
    *,
    case_sensitive: bool = True,
    max_count: int = 0,
    codec_for_name: Callable[[str | None], CidTextCodec | None] | None = None,
    metric_for_name: Callable[[str], Any] | None = None,
    reshaper: Reshaper | None = None,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
    _redaction: Any = None,
) -> tuple[bytes, int]:
    """Replace text inside PDF text-showing operands.

    ``max_count=0`` means unlimited. Replacement is attempted for literal and
    hex string operands used by ``Tj``, ``'``, ``"`` and inside ``TJ`` arrays,
    where the string elements are matched as one logical string. Consecutive
    text-showing operators (including line-moving operators ``'``/``"``, e.g. two
    adjacent ``Tj``, or a ``Tj`` followed by a ``'`` or ``TJ``) separated only by
    positionally-neutral operators are likewise joined into one logical run, so a
    phrase split across several show operators — common with kerning, per-word
    painting, or line breaks — is rewritten across the boundary: the replacement
    is placed in the first matched element and the remaining matched characters
    are removed from the others.

    Font and text-state changes (``Tf``/``Tc``/``Tw``/``Tz``/``TL``) do not
    move the pen and never break a run, so a phrase with a styled word in the
    middle is matched across the font change (each element keeps its own
    font's encoding). When *metric_for_name* provides advance widths, a
    positioning operator that continues the same baseline within a small gap
    also keeps the run open, and a word-sized gap is matched as a single
    space; without metrics any positioning or CTM change starts a new run.

    ``codec_for_name`` maps the segment's font resource name to a
    :class:`CidTextCodec` for composite (Type0) fonts, enabling matching over
    exactly decoded variable-length show strings. Fonts without a codec use
    the default Latin-1/UTF-16BE operand decoding.

    *search* may be a compiled :class:`re.Pattern` instead of a literal string
    (see :func:`prepare_search`), in which case *replacement* is a template and
    each match expands its own groups. The pattern is matched against **one
    logical run at a time**, which is what a run is for: it is the text the page
    paints as one, so ``^`` and ``$`` anchor to the run rather than to a line,
    and a pattern cannot reach across a break that starts a new run.
    """
    _validate_edit_args(search, max_count)
    active_budget = _resolve_load_budget(limits, budget)
    tokens = _lex(content, budget=active_budget)
    runs = _walk_show_runs(
        tokens,
        codec_for_name=codec_for_name,
        metric_for_name=metric_for_name,
        budget=active_budget,
    )
    replacements: list[tuple[int, int, bytes]] = []
    total = 0

    for run in runs:
        if max_count and total >= max_count:
            break
        remaining = 0 if max_count == 0 else max(max_count - total, 0)
        edits, count = _edit_run(
            run,
            search,
            replacement,
            case_sensitive=case_sensitive,
            max_count=remaining,
            budget=active_budget,
            reshaper=reshaper,
        )
        if count:
            active_budget.check(
                len(replacements) + len(edits),
                "max_container_items",
                "text edit replacements",
            )
            replacements.extend(edits)
            total += count

    if not replacements:
        return content, 0
    if _redaction is not None:
        replacements.extend(
            _redaction.metadata_edits(content, tokens, replacements, active_budget)
        )
    return _apply_replacements(content, replacements, budget=active_budget), total


def _is_number_word(value: str) -> bool:
    try:
        float(value)
        return True
    except ValueError:
        return False


def redact_text_in_content(
    content: bytes,
    search: str | re.Pattern[str],
    *,
    case_sensitive: bool = True,
    max_count: int = 0,
    codec_for_name: Callable[[str | None], CidTextCodec | None] | None = None,
    metric_for_name: Callable[[str], Any] | None = None,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
    context: Any = None,
) -> tuple[bytes, int]:
    """Remove text from simple text-showing operands.

    *search* may be a literal string or a compiled :class:`re.Pattern`, as for
    :func:`replace_text_in_content`.
    """
    from .redaction import RedactionContext

    return replace_text_in_content(
        content,
        search,
        "",
        case_sensitive=case_sensitive,
        max_count=max_count,
        codec_for_name=codec_for_name,
        metric_for_name=metric_for_name,
        limits=limits,
        budget=budget,
        _redaction=context if context is not None else RedactionContext(),
    )


def prepare_search(
    search: str | re.Pattern[str],
    *,
    regex: bool = False,
    case_sensitive: bool = True,
) -> str | re.Pattern[str]:
    """What the edit should look for: the literal string, or a compiled pattern.

    A compiled pattern is **always** treated as one, whatever *regex* says, so
    handing one over needs no flag; ``case_sensitive=False`` then adds
    ``IGNORECASE`` to the flags it already carries rather than discarding them.
    A string with ``regex=False`` is returned unchanged, which keeps the literal
    path -- a plain ``str.find`` scan -- exactly as it was.

    A pattern that cannot compile is reported as a validation error naming the
    position, rather than escaping as ``re.error`` from inside the engine.
    """
    if isinstance(search, re.Pattern):
        if not case_sensitive and not search.flags & re.IGNORECASE:
            return re.compile(search.pattern, search.flags | re.IGNORECASE)
        return search
    if not isinstance(search, str):
        raise TypeError("search must be a string or a compiled regular expression")
    if not regex:
        return search
    if search == "":
        raise ValueError("search must not be empty")
    try:
        return re.compile(search, 0 if case_sensitive else re.IGNORECASE)
    except re.error as error:
        raise PdfValidationException(
            f"search is not a usable regular expression: {error}"
        ) from None


def _validate_edit_args(search: str | re.Pattern[str], max_count: int) -> None:
    if isinstance(search, re.Pattern):
        if search.pattern == "":
            raise ValueError("search must not be empty")
    elif not isinstance(search, str):
        raise TypeError("search must be a string or a compiled regular expression")
    elif search == "":
        raise ValueError("search must not be empty")
    if int(max_count) < 0:
        raise ValueError("max_count must be greater than or equal to zero")


def _find_matches(
    full: str,
    search: str | re.Pattern[str],
    case_sensitive: bool,
    max_count: int,
    *,
    budget: _LoadBudget | None = None,
) -> list[tuple[int, int, re.Match[str] | None]]:
    """Non-overlapping ``(start, end, match)`` spans of *search* in *full*.

    *match* is the :class:`re.Match` for a pattern search, so a replacement can
    expand its groups, and ``None`` for a literal one -- where there is nothing
    to expand and the replacement is used as it is.

    A pattern that matches the **empty string** is skipped: an empty span
    removes nothing and has no character to inject at, and a pattern like
    ``\\d*`` would otherwise report a match between every pair of letters.
    """
    spans: list[tuple[int, int, re.Match[str] | None]] = []
    if isinstance(search, re.Pattern):
        for match in search.finditer(full):
            if match.start() == match.end():
                continue
            span = (match.start(), match.end(), match)
            if budget is None:
                spans.append(span)
            else:
                _append_checked(spans, span, budget, "text edit match spans")
            if max_count and len(spans) >= max_count:
                break
        return spans
    if case_sensitive:
        pos = 0
        step = len(search)
        while True:
            j = full.find(search, pos)
            if j < 0:
                break
            span = (j, j + step, None)
            if budget is None:
                spans.append(span)
            else:
                _append_checked(
                    spans,
                    span,
                    budget,
                    "text edit match spans",
                )
            pos = j + step
            if max_count and len(spans) >= max_count:
                break
    else:
        for m in re.finditer(re.escape(search), full, re.IGNORECASE):
            span = (m.start(), m.end(), None)
            if budget is None:
                spans.append(span)
            else:
                _append_checked(
                    spans,
                    span,
                    budget,
                    "text edit match spans",
                )
            if max_count and len(spans) >= max_count:
                break
    return spans


def _run_char_data(
    run: _Run,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
):
    """Decode a run into its logical string plus per-char metadata.

    Returns ``(infos, full, entries, seg_starts)``. ``infos[i]`` is
    ``(kind, text, units)`` per segment, where *kind* is ``"cid"`` (codes
    decoded through the segment codec), ``"virtual"`` (a synthesized gap), or
    the operand encoding (``"latin-1"``/``"utf-16-be-bom"``). CID units are
    ``(offset, length, text, opaque)``. ``entries[g]`` is
    ``(seg, unit, first, last, virtual, opaque)`` for the char at global index
    *g*. Opaque characters are barriers that can never belong to an editable
    match. ``seg_starts[i]`` is the global index of segment *i*'s first char.
    """
    active_budget = _resolve_load_budget(limits, budget)
    infos: list[tuple[str, str, list | None]] = []
    for seg in run.segments:
        if seg.token is None:
            info = ("virtual", seg.gap_text, None)
        elif seg.codec is not None:
            decoded = seg.codec.decode_units(seg.token.value, budget=active_budget)
            units = [
                (offset, length, "\ufffc" if text is None else text, text is None)
                for offset, length, text in decoded
            ]
            info = ("cid", "".join(unit[2] for unit in units), units)
        else:
            text, encoding = _decode_operand(seg.token.value)
            info = (encoding, text, None)
        _append_checked(
            infos,
            info,
            active_budget,
            "text edit decoded run segments",
        )

    full_parts: list[str] = []
    entries: list[tuple[int, int, bool, bool, bool]] = []
    seg_starts: list[int] = []
    pos = 0
    for si, (kind, text, units) in enumerate(infos):
        _append_checked(
            seg_starts,
            pos,
            active_budget,
            "text edit segment offsets",
        )
        if kind == "cid":
            for ui, (_off, _length, unit_text, opaque) in enumerate(units):
                m = len(unit_text)
                for ci in range(m):
                    _append_checked(
                        entries,
                        (si, ui, ci == 0, ci == m - 1, False, opaque),
                        active_budget,
                        "text edit decoded characters",
                    )
        else:
            virtual = kind == "virtual"
            for ci in range(len(text)):
                _append_checked(
                    entries,
                    (si, ci, True, True, virtual, False),
                    active_budget,
                    "text edit decoded characters",
                )
        _append_checked(
            full_parts,
            text,
            active_budget,
            "text edit logical string parts",
        )
        pos += len(text)
        active_budget.check(
            pos,
            "max_container_items",
            "text edit logical characters",
        )
    return infos, "".join(full_parts), entries, seg_starts


def _search_variants(search: str | re.Pattern[str]) -> list[str | re.Pattern[str]]:
    """Return the forms of *search* to look for in a decoded (visual-order) run.

    A right-to-left or complex-script phrase is stored in a content stream in
    visual order, so the logical search string never matches directly. When the
    optional bidi dependency is present the reordered (display) form is added, so
    an RTL phrase can be located and reshaped. LTR/ASCII searches are unchanged.

    A **pattern** is matched as it is. Reordering a regular expression's source
    into visual order would not reorder what it matches -- the grammar is not
    text -- so an RTL phrase is looked for with a literal rather than a pattern.
    """
    from .text_layout import needs_shaping

    if isinstance(search, re.Pattern):
        return [search]
    variants: list[str | re.Pattern[str]] = [search]
    if needs_shaping(search):
        try:
            from bidi.algorithm import get_display
        except ImportError:
            return variants
        visual = get_display(search)
        if visual and visual != search:
            variants.append(visual)
    return variants


def _aligned_spans(
    full: str,
    entries: list[tuple[int, int, bool, bool, bool, bool]],
    search: str | re.Pattern[str],
    case_sensitive: bool,
    max_count: int,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> list[tuple[int, int, re.Match[str] | None]]:
    """Match spans that cover whole code units and at least one real char.

    A span ending inside a multi-char code unit (a ligature) cannot be
    spliced code-exactly and is skipped; a span covering only synthesized gap
    chars has nothing to edit. Right-to-left phrases are also matched in their
    visual (display) order; overlapping candidates keep the earliest.
    """
    active_budget = _resolve_load_budget(limits, budget)
    candidates: list[tuple[int, int, re.Match[str] | None]] = []
    for variant in _search_variants(search):
        for span in _find_matches(
            full,
            variant,
            case_sensitive,
            0,
            budget=active_budget,
        ):
            _append_checked(
                candidates,
                span,
                active_budget,
                "text edit candidate match spans",
            )
    # On the span alone: a re.Match has no ordering, so a tuple sort would
    # compare two of them whenever two variants found the same span.
    candidates.sort(key=lambda candidate: candidate[:2])
    kept: list[tuple[int, int, re.Match[str] | None]] = []
    last_end = -1
    for s, e, match in candidates:
        if s < last_end:
            continue  # overlaps an already-kept span
        if not entries[s][2] or not entries[e - 1][3]:
            continue
        if all(entries[i][4] for i in range(s, e)):
            continue
        if any(entries[i][5] for i in range(s, e)):
            continue
        _append_checked(
            kept,
            (s, e, match),
            active_budget,
            "text edit aligned match spans",
        )
        last_end = e
        if max_count and len(kept) >= max_count:
            break
    return kept


@dataclass
class _ReshapeAuthorRequest:
    """A shaped replacement the engine must author with a fresh embedded font."""

    text: str
    origin_trm: tuple
    pen_x: float
    pen_y: float
    size: float


class Reshaper:
    """Policy for shaping complex-script replacements during a text edit.

    ``inline_codes`` is the *reuse* branch: shape the replacement against the
    run's own embedded font and return spliceable two-byte codes, or ``None``
    when that font cannot represent the shaped run in place. ``request_author``
    is the *author* branch: record a request for the engine to draw the shaped
    replacement with a freshly embedded font, returning ``True`` when it can.
    When neither branch applies the caller raises rather than emit misshaped
    bytes.
    """

    def __init__(self, *, can_author: bool, budget: _LoadBudget) -> None:
        self.can_author = can_author
        self._budget = budget
        self.author_requests: list[_ReshapeAuthorRequest] = []

    def inline_codes(self, replacement: str, metric: Any) -> bytes | None:
        return _shape_replacement_codes(replacement, metric, self._budget)

    def request_author(
        self,
        replacement: str,
        origin_trm: tuple | None,
        pen_x: float,
        pen_y: float,
        size: float,
    ) -> bool:
        if not self.can_author or origin_trm is None:
            return False
        a, b, c, d, _e, _f = origin_trm
        # Only an upright, uniformly scaled run can be re-authored in page space
        # from a single (x, y, size); rotation/shear/non-uniform scale is refused.
        if abs(b) > 1e-6 or abs(c) > 1e-6 or a <= 1e-9 or d <= 1e-9:
            return False
        if abs(a - d) > 1e-6 * max(1.0, abs(a)):
            return False
        self._budget.check(
            len(self.author_requests) + 1,
            "max_container_items",
            "text edit reshape author requests",
        )
        self.author_requests.append(
            _ReshapeAuthorRequest(replacement, origin_trm, pen_x, pen_y, size)
        )
        return True


def _shape_replacement_codes(
    replacement: str,
    metric: Any,
    budget: _LoadBudget,
) -> bytes | None:
    """Shape *replacement* into the run's own embedded font, or ``None``.

    Returns spliceable two-byte Identity codes when every shaped glyph maps back
    to a CID with a matching /W advance and no GPOS offset; otherwise ``None`` so
    the caller can fall back to the author branch. Raises when the optional
    text-layout stack is missing, so a complex replacement never silently
    degrades to an unshaped byte splice.
    """
    program = getattr(metric, "shaping_program", None)
    gid_to_cid = getattr(metric, "gid_to_cid", None)
    if not program or gid_to_cid is None:
        return None
    from .text_layout import shape_single_font_line

    try:
        line = shape_single_font_line(program, replacement)
    except FontEmbeddingException:
        return None  # a needed glyph is missing from this embedded font
    out = bytearray()
    pen = 0.0
    for glyph in line.glyphs:
        cid = gid_to_cid(glyph.gid)
        if cid is None or not 0 <= cid <= 0xFFFF:
            return None
        native = metric.width_of(cid) / 1000.0
        if (
            abs(glyph.x - pen) > _RESHAPE_EPS
            or abs(glyph.y) > _RESHAPE_EPS
            or abs(glyph.x_advance - native) > _RESHAPE_EPS
        ):
            return None
        out += cid.to_bytes(2, "big")
        pen += glyph.x_advance
    budget.check(
        len(out),
        "max_container_items",
        "text edit shaped replacement codes",
    )
    return bytes(out)


def _target_text_pen(
    seg: _RunSegment,
    units: list,
    t_unit: int,
    budget: _LoadBudget,
) -> tuple[float, float] | None:
    """Text-space ``(x, y)`` of the target unit, or ``None`` if untrackable."""
    if seg.pen is None or seg.token is None or seg.codec is None:
        return None
    offset = units[t_unit][0]
    prefix = seg.token.value[:offset]
    advance = _string_advance(
        prefix,
        seg.codec,
        seg.metric,
        seg.size,
        seg.char_spacing,
        seg.word_spacing,
        seg.h_scale,
        budget=budget,
    )
    if advance is None:
        return None
    return (seg.pen[0] + advance, seg.pen[1] + seg.rise)


def _encode_cid_replacement(
    replacement: str,
    run: _Run,
    seg: _RunSegment,
    units: list,
    t_unit: int,
    *,
    reshaper: Reshaper | None,
    budget: _LoadBudget,
) -> bytes:
    """Return the replacement bytes for a composite target, reshaping if needed.

    Simple LTR/ASCII replacements keep the exact reverse-``ToUnicode`` splice.
    Complex-script replacements are shaped: reused in the run's own font when
    possible, otherwise deferred to the author branch, otherwise refused.
    """
    from .text_layout import needs_shaping

    if reshaper is not None and needs_shaping(replacement):
        codes = reshaper.inline_codes(replacement, seg.metric)
        if codes is not None:
            return codes
        pen = _target_text_pen(seg, units, t_unit, budget)
        if pen is not None and reshaper.request_author(
            replacement, run.origin_trm, pen[0], pen[1], seg.size
        ):
            return b""  # matched codes removed; shaped run authored separately
        raise FontEmbeddingException(
            "Cannot reshape the replacement into this document's embedded font. "
            "Pass font=... so a shaping-capable font can be embedded, and ensure "
            "the run's placement is upright."
        )
    encoded = seg.codec.encode(replacement)
    if encoded is None:
        raise PdfValidationException(
            "Replacement text cannot be encoded with this font's composite "
            "encoding."
        )
    return encoded


def _expand_replacement(
    replacement: str, match: re.Match[str] | None
) -> str:
    """The text to inject for one match.

    With a pattern the replacement is a **template**: ``\\1`` and ``\\g<name>``
    stand for what the match captured, exactly as :meth:`re.Match.expand`
    defines them, which is also what :func:`re.sub` does. A literal search has
    nothing to expand, so its replacement is used as it is -- a backslash in it
    stays a backslash.
    """
    if match is None:
        return replacement
    try:
        return match.expand(replacement)
    except (re.error, IndexError) as error:
        raise PdfValidationException(
            f"replacement is not a usable template for this pattern: {error}"
        ) from None


def _edit_run(
    run: _Run,
    search: str | re.Pattern[str],
    replacement: str,
    *,
    case_sensitive: bool,
    max_count: int,
    budget: _LoadBudget,
    reshaper: Reshaper | None = None,
    _spans: list[tuple[int, int, re.Match[str] | None]] | None = None,
    _replacement_for_span: Callable[[int, int], str] | None = None,
) -> tuple[list[tuple[int, int, bytes]], int]:
    """Match *search* across the run's logical string and rewrite operands.

    The matched characters are removed from every element they cover and the
    replacement is injected into the element holding the first real matched
    char. Simple-font elements are re-encoded with their own literal/hex
    style and Latin-1/UTF-16BE encoding; composite-font elements are spliced
    byte-for-byte per complete character code and the replacement is encoded
    through the codec's exact unambiguous reverse mapping. Untouched elements
    are left byte-for-byte intact; synthesized gaps have no bytes to edit.
    """
    segs = run.segments
    infos, full, entries, seg_starts = _run_char_data(run, budget=budget)
    if not full:
        return [], 0
    spans = _spans if _spans is not None else _aligned_spans(
        full,
        entries,
        search,
        case_sensitive,
        max_count,
        budget=budget,
    )
    if not spans:
        return [], 0

    budget.check(
        len(full),
        "max_container_items",
        "text edit coverage flags",
    )
    covered = [False] * len(full)
    inject: dict[int, dict[int, Any]] = {}  # seg -> unit/char index -> payload
    for s, e, match in spans:
        for i in range(s, e):
            covered[i] = True
        target = next(i for i in range(s, e) if not entries[i][4])
        t_seg, t_unit = entries[target][0], entries[target][1]
        # Each match brings its own replacement: with a pattern the template
        # may name the groups this match captured, so it cannot be expanded
        # once for the whole run.
        text_for_match = (
            _replacement_for_span(s, e)
            if _replacement_for_span is not None
            else _expand_replacement(replacement, match)
        )
        if infos[t_seg][0] == "cid":
            payload: Any = b""
            if text_for_match:
                payload = _encode_cid_replacement(
                    text_for_match,
                    run,
                    segs[t_seg],
                    infos[t_seg][2],
                    t_unit,
                    reshaper=reshaper,
                    budget=budget,
                )
        else:
            payload = text_for_match
        if t_seg not in inject:
            budget.check(
                len(inject) + 1,
                "max_container_items",
                "text edit replacement segment map",
            )
            inject[t_seg] = {}
        segment_inject = inject[t_seg]
        if t_unit not in segment_inject:
            budget.check(
                len(segment_inject) + 1,
                "max_container_items",
                "text edit replacement unit map",
            )
        segment_inject[t_unit] = payload

    edits: list[tuple[int, int, bytes]] = []
    for si, seg in enumerate(segs):
        kind, text, units = infos[si]
        if kind == "virtual":
            continue
        g0 = seg_starts[si]
        if si not in inject and not any(
            covered[g0 + j] for j in range(len(text))
        ):
            continue  # leave unmatched elements byte-for-byte intact
        token = seg.token
        seg_inject = inject.get(si, {})
        if kind == "cid":
            raw = token.value
            out = bytearray()
            local = 0
            for ui, (off, length, unit_text, _opaque) in enumerate(units):
                payload = seg_inject.get(ui)
                if payload is not None:
                    out += payload
                unit_covered = bool(unit_text) and covered[g0 + local]
                if not unit_covered:
                    out += raw[off : off + length]
                local += len(unit_text)
            _append_checked(
                edits,
                (token.start, token.end, _format_operand(bytes(out), token.style)),
                budget,
                "text edit run replacements",
            )
        else:
            parts: list[str] = []
            for j, ch in enumerate(text):
                if j in seg_inject:
                    _append_checked(
                        parts,
                        seg_inject[j],
                        budget,
                        "text edit replacement string parts",
                    )
                if not covered[g0 + j]:
                    _append_checked(
                        parts,
                        ch,
                        budget,
                        "text edit replacement string parts",
                    )
            new_text = "".join(parts)
            if new_text == text:
                continue
            _append_checked(
                edits,
                (
                    token.start,
                    token.end,
                    _format_operand(_encode_operand(new_text, kind), token.style),
                ),
                budget,
                "text edit run replacements",
            )
    return edits, len(spans)


def _decode_operand(raw: bytes) -> tuple[str, str]:
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace"), "utf-16-be-bom"
    return raw.decode("latin-1"), "latin-1"


def _encode_operand(text: str, encoding: str) -> bytes:
    if encoding == "utf-16-be-bom":
        return b"\xfe\xff" + text.encode("utf-16-be")
    try:
        return text.encode("latin-1")
    except UnicodeEncodeError as exc:
        raise PdfValidationException(
            "Replacement text must be encodable as Latin-1 for this content stream."
        ) from exc


def _format_operand(raw: bytes, style: str) -> bytes:
    if style == "hex":
        return b"<" + raw.hex().upper().encode("ascii") + b">"
    return _literal_string(raw)


def _literal_string(raw: bytes) -> bytes:
    out = bytearray(b"(")
    for byte in raw:
        if byte == 0x0A:
            out.extend(b"\\n")
        elif byte == 0x0D:
            out.extend(b"\\r")
        elif byte == 0x09:
            out.extend(b"\\t")
        elif byte == 0x08:
            out.extend(b"\\b")
        elif byte == 0x0C:
            out.extend(b"\\f")
        elif byte in (0x28, 0x29, 0x5C):
            out.append(0x5C)
            out.append(byte)
        elif byte < 0x20 or byte > 0x7E:
            out.extend(f"\\{byte:03o}".encode("ascii"))
        else:
            out.append(byte)
    out.append(0x29)
    return bytes(out)


def _apply_replacements(
    content: bytes,
    replacements: Iterable[tuple[int, int, bytes]],
    *,
    budget: _LoadBudget | None = None,
) -> bytes:
    out = bytearray(content)
    ordered = sorted(replacements, key=lambda item: item[0], reverse=True)
    if budget is not None:
        budget.check(
            len(ordered),
            "max_container_items",
            "text edit ordered replacements",
        )
    for start, end, value in ordered:
        out[start:end] = value
    return bytes(out)


def _append_token(
    tokens: list[_Token],
    token: _Token,
    budget: _LoadBudget,
) -> None:
    count = len(tokens) + 1
    budget.check(
        count,
        "max_content_tokens",
        "text edit content tokens",
    )
    budget.check(
        count,
        "max_container_items",
        "text edit token list items",
    )
    tokens.append(token)


def _lex(
    data: bytes,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
    skip_inline_images: bool = False,
) -> list[_Token]:
    active_budget = _resolve_load_budget(limits, budget)
    active_budget.check(
        len(data),
        "max_content_stream_bytes",
        "text edit content stream bytes",
    )
    tokens: list[_Token] = []
    nesting: list[str] = []
    inline_text: str | None = None

    def push_nesting(kind: str) -> None:
        depth = len(nesting) + 1
        active_budget.check(
            depth,
            "max_nesting_depth",
            "text edit content structure depth",
        )
        _append_checked(
            nesting,
            kind,
            active_budget,
            "text edit content structure stack items",
        )

    def pop_nesting(kind: str) -> None:
        if nesting and nesting[-1] == kind:
            nesting.pop()

    i = 0
    n = len(data)
    while i < n:
        byte = data[i]
        if byte in _WHITESPACE:
            i += 1
            continue
        if byte == 0x25:
            i = _skip_comment(data, i)
            continue
        if byte == 0x28:
            token, i = _read_literal(
                data,
                i,
                budget=active_budget,
                outer_depth=len(nesting),
            )
            _append_token(tokens, token, active_budget)
            continue
        if byte == 0x3C:
            if i + 1 < n and data[i + 1] == 0x3C:
                push_nesting("dict")
                _append_token(
                    tokens,
                    _Token("word", "<<", i, i + 2),
                    active_budget,
                )
                i += 2
                continue
            token, i = _read_hex(data, i)
            _append_token(tokens, token, active_budget)
            continue
        if byte == 0x3E:
            if i + 1 < n and data[i + 1] == 0x3E:
                _append_token(
                    tokens,
                    _Token("word", ">>", i, i + 2),
                    active_budget,
                )
                pop_nesting("dict")
                i += 2
            else:
                i += 1
            continue
        if byte == 0x5B:
            push_nesting("array")
            _append_token(
                tokens,
                _Token("array_start", "[", i, i + 1),
                active_budget,
            )
            i += 1
            continue
        if byte == 0x5D:
            _append_token(
                tokens,
                _Token("array_end", "]", i, i + 1),
                active_budget,
            )
            pop_nesting("array")
            i += 1
            continue
        if byte == 0x2F:
            token, i = _read_name(data, i)
            _append_token(tokens, token, active_budget)
            continue
        start = i
        token, i = _read_word(data, i)
        if i == start:
            # Consume unsupported or unmatched delimiters so malformed input
            # cannot make the lexer spin without advancing.
            i += 1
            continue
        _append_token(tokens, token, active_budget)
        if skip_inline_images and token.value == "BI":
            from .inline_image import inline_image_end

            if inline_text is None:
                inline_text = data.decode("latin-1")
            i = inline_image_end(inline_text, i, limits=active_budget.limits)
    return tokens


def _skip_comment(data: bytes, i: int) -> int:
    n = len(data)
    while i < n and data[i] not in (0x0A, 0x0D):
        i += 1
    return i


def _read_literal(
    data: bytes,
    i: int,
    *,
    budget: _LoadBudget,
    outer_depth: int,
) -> tuple[_Token, int]:
    start = i
    i += 1
    depth = 1
    budget.check(
        outer_depth + depth,
        "max_nesting_depth",
        "text edit literal string nesting",
    )
    out = bytearray()
    n = len(data)
    while i < n and depth > 0:
        byte = data[i]
        if byte == 0x5C:
            i += 1
            if i >= n:
                break
            esc = data[i]
            if esc == 0x6E:
                out.append(0x0A)
            elif esc == 0x72:
                out.append(0x0D)
            elif esc == 0x74:
                out.append(0x09)
            elif esc == 0x62:
                out.append(0x08)
            elif esc == 0x66:
                out.append(0x0C)
            elif esc in (0x28, 0x29, 0x5C):
                out.append(esc)
            elif esc in (0x0A, 0x0D):
                if esc == 0x0D and i + 1 < n and data[i + 1] == 0x0A:
                    i += 1
            elif 0x30 <= esc <= 0x37:
                digits = bytearray([esc])
                for _ in range(2):
                    if i + 1 < n and 0x30 <= data[i + 1] <= 0x37:
                        i += 1
                        digits.append(data[i])
                    else:
                        break
                out.append(int(digits.decode("ascii"), 8) & 0xFF)
            else:
                out.append(esc)
        elif byte == 0x28:
            depth += 1
            budget.check(
                outer_depth + depth,
                "max_nesting_depth",
                "text edit literal string nesting",
            )
            out.append(byte)
        elif byte == 0x29:
            depth -= 1
            if depth > 0:
                out.append(byte)
        else:
            out.append(byte)
        i += 1
    return _Token("string", bytes(out), start, i, "literal"), i


def _read_hex(data: bytes, i: int) -> tuple[_Token, int]:
    start = i
    i += 1
    chars = bytearray()
    n = len(data)
    while i < n:
        byte = data[i]
        if byte == 0x3E:
            i += 1
            break
        if byte not in _WHITESPACE:
            chars.append(byte)
        i += 1
    if len(chars) % 2:
        chars.append(0x30)
    try:
        value = bytes.fromhex(chars.decode("ascii"))
    except ValueError:
        value = b""
    return _Token("string", value, start, i, "hex"), i


def _read_name(data: bytes, i: int) -> tuple[_Token, int]:
    start = i
    i += 1
    n = len(data)
    while i < n and data[i] not in _WHITESPACE + _DELIMITERS:
        i += 1
    return _Token("name", data[start:i].decode("latin-1"), start, i), i


def _read_word(data: bytes, i: int) -> tuple[_Token, int]:
    start = i
    n = len(data)
    while i < n and data[i] not in _WHITESPACE + _DELIMITERS:
        i += 1
    return _Token("word", data[start:i].decode("latin-1"), start, i), i
