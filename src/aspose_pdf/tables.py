"""Tables: rows, cells, and the measurements that put them on a page.

A table is built and then placed, which is what a package with no flow layout
can honestly offer::

    from aspose_pdf import Document, PageSize, Table

    table = Table(column_widths=[220, 70, 90], border_width=0.75)
    table.add_row(["Item", "Qty", "Price"], header=True)
    table.add_row(["Widget, the larger kind", "2", "9.99"])
    table.add_row(["Grommet", "14", "0.40"])

    with Document() as document:
        page = document.pages.add(PageSize.A4)
        page.add_table(table, 60, 760)
        document.save("invoice.pdf")

Cell text is wrapped to the column's width with the font's own advances, rows
grow to hold what they are given, and a table taller than the page continues onto
the next one -- repeating the header rows, which is the reason a header is marked
as one. Everything is measured in PDF points, with ``y`` counting up from the
bottom of the page as it does everywhere else in the package.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, BinaryIO

from aspose_pdf.color import Color
from aspose_pdf.exceptions import PdfValidationException
from aspose_pdf.interactive import Action, Destination
from aspose_pdf.load_limits import PdfLoadLimits

__all__ = ["BorderCornerStyle", "BorderInfo", "BorderSide", "Cell", "Row", "Table", "TableBroken"]


class BorderSide(str, Enum):  # noqa: UP042
    """Enumerates the border sides.

    Mirrors Aspose.PDF for .NET's BorderSide enumeration.
    """

    NONE = "None"
    """No border."""

    LEFT = "Left"
    """Left border."""

    TOP = "Top"
    """Top border."""

    RIGHT = "Right"
    """Right border."""

    BOTTOM = "Bottom"
    """Bottom border."""

    ALL = "All"
    """All sides borders. It has the same meaning when using Box."""

    BOX = "Box"
    """Four sides borders."""


class BorderCornerStyle(str, Enum):  # noqa: UP042
    """Enumerates the border corner styles for border.

    Mirrors Aspose.PDF for .NET's BorderCornerStyle enumeration.

    Note: The enum member names are ``NONE`` and ``ROUND`` (uppercase) since
    ``None`` is a Python keyword and cannot be used as a valid identifier.
    Aliases ``None_`` and ``Round`` are provided for compatibility.
    """

    NONE = "None"
    """None border style - straight corners."""

    ROUND = "Round"
    """Round border style - rounded corners."""

    # Aliases for compatibility with Aspose.PDF for .NET naming
    # Note: None cannot be used as it is a Python keyword
    None_ = NONE
    """Alias for NONE."""

    Round = ROUND
    """Alias for ROUND."""


class BorderInfo:
    """Represents border for graphics elements.

    This class is used to define borders for tables and other graphics elements.
    It supports various constructor signatures to match Aspose.PDF for .NET.

    Constructors:
        BorderInfo() - Default constructor
        BorderInfo(border_side) - Border with a single side
        BorderInfo(border_side, border_width) - Border with side and width
        BorderInfo(border_side, border_color) - Border with side and color
        BorderInfo(border_side, border_width, border_color) - Full border definition
    """

    __slots__ = ("_border_color", "_border_corner_radius", "_border_side", "_border_width")

    def __init__(
        self,
        border_side: BorderSide | None = None,
        border_width: float | Color | None = None,
        border_color: Color | None = None,
    ) -> None:
        """Initialize a border.

        The constructor accepts multiple signatures to match Aspose.PDF for .NET:

        - BorderInfo() - Default constructor, all values are None
        - BorderInfo(border_side) - Only side specified
        - BorderInfo(border_side, border_width) - Side and width
        - BorderInfo(border_side, border_color) - Side and color
        - BorderInfo(border_side, border_width, border_color) - Full definition

        Args:
            border_side: The side(s) of the border (BorderSide enum).
            border_width: The width of the border in points, or a Color if
                border_color is not provided (used to distinguish 2-arg forms).
            border_color: The color of the border.

        The constructor determines which form is used based on the types of
        arguments provided:
        - 1 arg (border_side): side only
        - 2 args: if second arg is Color, it's (side, color); otherwise (side, width)
        - 3 args: (side, width, color)

        Raises:
            TypeError: If border_side is not a BorderSide or None, if border_width
                is not a number or Color, or if border_color is not a Color.
        """
        from aspose_pdf.color import Color

        # Validate border_side
        if border_side is not None and not isinstance(border_side, BorderSide):
            raise TypeError(
                f"border_side must be a BorderSide enum or None, not {type(border_side).__name__!r}"
            )

        # Validate border_color
        if border_color is not None and not isinstance(border_color, Color):
            raise TypeError(
                f"border_color must be a Color or None, not {type(border_color).__name__!r}"
            )

        self._border_side = border_side
        self._border_color = border_color

        # Determine if second argument is width or color
        if border_width is not None:
            if isinstance(border_width, Color):
                # border_color argument was None, use border_width as color
                self._border_color = border_width
                self._border_width = None
            elif isinstance(border_width, (int, float)) and not isinstance(border_width, bool):
                self._border_width = float(border_width)
            else:
                raise TypeError(
                    f"border_width must be a number or Color, not {type(border_width).__name__!r}"
                )
        else:
            self._border_width = None

        self._border_corner_radius: float | None = None

    @property
    def border_side(self) -> BorderSide | None:
        """Get the border side(s)."""
        return self._border_side

    @border_side.setter
    def border_side(self, value: BorderSide | None) -> None:
        """Set the border side(s)."""
        self._border_side = value

    @property
    def border_width(self) -> float | None:
        """Get the border width in points."""
        return self._border_width

    @border_width.setter
    def border_width(self, value: float | None) -> None:
        """Set the border width in points."""
        self._border_width = value

    @property
    def border_color(self) -> Color | None:
        """Get the border color."""
        return self._border_color

    @border_color.setter
    def border_color(self, value: Color | None) -> None:
        """Set the border color."""
        self._border_color = value

    @property
    def rounded_border_radius(self) -> float | None:
        """Get the rounded border radius."""
        return self._border_corner_radius

    @rounded_border_radius.setter
    def rounded_border_radius(self, value: float | None) -> None:
        """Set the rounded border radius."""
        self._border_corner_radius = value

    def __repr__(self) -> str:
        parts = []
        if self._border_side is not None:
            parts.append(f"border_side={self._border_side.name!r}")
        if self._border_width is not None:
            parts.append(f"border_width={self._border_width!r}")
        if self._border_color is not None:
            parts.append(f"border_color={self._border_color!r}")
        if self._border_corner_radius is not None:
            parts.append(f"rounded_border_radius={self._border_corner_radius!r}")
        return f"BorderInfo({', '.join(parts)})"


class TableBroken(str, Enum):  # noqa: UP042
    """How a table breaks across pages.

    Mirrors Aspose.PDF for .NET's TableBroken enumeration.
    """

    NONE = "None"
    """No broken - table behaves normally."""
    VERTICAL = "Vertical"
    """Vertical broken - continues on next page."""
    VERTICAL_IN_SAME_PAGE = "VerticalInSamePage"
    """Vertical broken in same page."""
    IS_IN_NEXT_PAGE = "IsInNextPage"
    """Broken to next page."""

#: How a cell's text sits across its width and down its height.
_HORIZONTAL = ("left", "center", "centre", "right")
_VERTICAL = ("top", "middle", "center", "centre", "bottom")
_BORDER_SIDES = ("top", "right", "bottom", "left")


def _cell_link(value: Any) -> Action | Destination | str | None:
    """Check the target type without needing a document or resolving a page."""
    if value is not None and not isinstance(value, (Action, Destination, str)):
        raise TypeError("link must be an Action, a Destination, a destination name or None")
    return value


def _positive(value: Any, name: str, *, allow_zero: bool = False) -> float:
    """*value* as a finite number, refused when it cannot be a measurement."""
    if isinstance(value, bool):
        raise PdfValidationException(f"{name} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise PdfValidationException(f"{name} must be a number") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise PdfValidationException(f"{name} must be finite")
    if number < 0 or (number == 0 and not allow_zero):
        limit = "not be negative" if allow_zero else "be above zero"
        raise PdfValidationException(f"{name} must {limit}")
    return number


def _border_sides(value: Any, name: str) -> dict[str, Any] | None:
    """Validate and copy a partial mapping of side widths or colours."""
    if value is None:
        return None
    if not isinstance(value, Mapping) or any(
        side not in _BORDER_SIDES for side in value
    ):
        raise PdfValidationException(
            f"{name} must map side names: top, right, bottom, left"
        )
    from aspose_pdf.engine.content_authoring import normalize_color

    result = {}
    for side, item in value.items():
        label = f"{name}[{side!r}]"
        if name == "border_widths":
            result[side] = _positive(item, label, allow_zero=True)
        elif item is None:
            result[side] = None
        else:
            try:
                result[side] = normalize_color(item)
            except (PdfValidationException, OverflowError) as exc:
                raise PdfValidationException(f"{label}: {exc}") from exc
    return result


def _alignment(value: Any, allowed: tuple[str, ...], name: str) -> str | None:
    """One of *allowed*, normalised, or ``None`` when nothing was said."""
    if value is None:
        return None
    key = str(value).strip().lower()
    if key not in allowed:
        raise PdfValidationException(
            f"{name} is one of: " + ", ".join(sorted(set(allowed)))
        )
    if key in ("centre", "center"):
        return "center" if name == "alignment" else "middle"
    return key


@dataclass
class Cell:
    """One cell of a table: what it says, and how it says it.

    Every style is ``None`` by default, which means *take the row's, then the
    table's* -- so a table is styled once and a cell only says where it differs.
    ``border_widths`` and ``border_colors`` map any of ``top``, ``right``,
    ``bottom`` and ``left`` to overrides of the uniform border style. A width
    of zero or a side colour of ``None`` hides that side.

    ``link`` makes the whole cell clickable: pass an ``Action`` such as
    ``URIAction``, a ``Destination``, or a named destination string. Strings
    name destinations; wrap web addresses in ``URIAction``. ``None`` adds no
    link. Links keep the cell's existing text and visual style.
    Local destination pages must exist when the table is placed. A linked
    header cell gets a separate link each time the header is repeated.
    """

    text: str = ""
    column_span: int = 1
    alignment: str | None = None
    vertical_alignment: str | None = None
    background_color: Any = None
    text_color: Any = None
    font_size: float | None = None
    font_name: str | None = None
    padding: float | None = None
    border_width: float | None = None
    border_color: Any = None
    is_header: bool | None = None
    border_widths: Mapping[str, float] | None = None
    border_colors: Mapping[str, Any] | None = None
    link: Action | Destination | str | None = None

    @property
    def col_span(self) -> int:
        """Gets or sets the column span.

        This property provides a compatibility alias for Aspose.PDF for .NET
        code that expects ``Cell.ColSpan``. It returns the same value as
        :attr:`column_span` and can be assigned to in the same way.
        """
        return self.column_span

    @col_span.setter
    def col_span(self, value: int) -> None:
        if isinstance(value, bool):
            raise PdfValidationException("column_span is a whole number from one")
        if int(value) != value:
            raise PdfValidationException("column_span is a whole number from one")
        if int(value) < 1:
            raise PdfValidationException("column_span is a whole number from one")
        self.column_span = int(value)

    def __post_init__(self) -> None:
        self.text = "" if self.text is None else str(self.text)
        if isinstance(self.column_span, bool):
            raise PdfValidationException("column_span is a whole number from one")
        if int(self.column_span) != self.column_span:
            raise PdfValidationException("column_span is a whole number from one")
        if int(self.column_span) < 1:
            raise PdfValidationException("column_span is a whole number from one")
        self.column_span = int(self.column_span)
        self.alignment = _alignment(self.alignment, _HORIZONTAL, "alignment")
        self.vertical_alignment = _alignment(
            self.vertical_alignment, _VERTICAL, "vertical_alignment"
        )
        if self.font_size is not None:
            self.font_size = _positive(self.font_size, "font_size")
        if self.padding is not None:
            self.padding = _positive(self.padding, "padding", allow_zero=True)
        if self.border_width is not None:
            self.border_width = _positive(
                self.border_width, "border_width", allow_zero=True
            )
        self.border_widths = _border_sides(self.border_widths, "border_widths")
        self.border_colors = _border_sides(self.border_colors, "border_colors")
        _cell_link(self.link)


@dataclass
class Row:
    """One row of a table: its cells, and what they have in common.

    Border defaults override the table's, with per-side mappings applied after
    uniform width and colour. Each cell can override the resulting defaults.
    """

    cells: list[Cell] = field(default_factory=list)
    height: float | None = None
    background_color: Any = None
    text_color: Any = None
    font_size: float | None = None
    font_name: str | None = None
    header: bool = False
    border_width: float | None = None
    border_color: Any = None
    border_widths: Mapping[str, float] | None = None
    border_colors: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        self.cells = [
            cell if isinstance(cell, Cell) else Cell(str(cell)) for cell in self.cells
        ]
        if self.height is not None:
            self.height = _positive(self.height, "height")
        if self.font_size is not None:
            self.font_size = _positive(self.font_size, "font_size")
        self.header = bool(self.header)
        if self.border_width is not None:
            self.border_width = _positive(
                self.border_width, "border_width", allow_zero=True
            )
        self.border_widths = _border_sides(self.border_widths, "border_widths")
        self.border_colors = _border_sides(self.border_colors, "border_colors")

    def add_cell(self, text: Any = "", **options: Any) -> Cell:
        """Append a cell and return it."""
        cell = text if isinstance(text, Cell) else Cell(str(text), **options)
        if isinstance(text, Cell) and options:
            raise PdfValidationException(
                "A Cell carries its own options; pass one or the other"
            )
        self.cells.append(cell)
        return cell

    @property
    def column_count(self) -> int:
        """How many columns this row covers, spans counted."""
        return sum(cell.column_span for cell in self.cells)


@dataclass
class Table:
    """A table of rows, ready to be placed on a page.

    ``column_widths`` are in points and decide the table's width. Without them,
    ``columns`` (or the widest row) splits ``width`` -- or the room left on the
    page -- into equal columns. Set ``auto_column_widths=True`` to distribute
    that space by measured content instead. Fonts, sizes, padding, headers and
    column spans are considered. Explicit ``column_widths`` take precedence.

    The styles here are the defaults every row and cell falls back to:
    ``font_name`` and ``font_size`` for the text, ``font`` to embed a Unicode
    font instead, ``padding`` inside each cell, ``border_width`` and
    ``border_color`` for the lines, ``background_color`` behind the cells, and
    ``header_background_color``/``header_text_color``/``header_font_size`` for the
    rows marked as headers. ``repeat_header`` repeats those rows at the top of
    every page the table continues onto.

    ``border_widths`` and ``border_colors`` are partial mappings keyed by
    ``top``, ``right``, ``bottom`` and ``left``. At each level (table, row, cell),
    uniform border styles override inherited defaults, then per-side entries
    override the uniform styles. Width zero or a side colour of ``None`` hides
    that side. Width and colour inherit independently.
    """

    rows: list[Row] = field(default_factory=list)
    column_widths: list[float] | None = None
    columns: int | None = None
    width: float | None = None
    padding: float = 4.0
    font_name: str = "Helvetica"
    font_size: float = 10.0
    font: Any = None
    text_color: Any = (0.0, 0.0, 0.0)
    alignment: str = "left"
    vertical_alignment: str = "top"
    line_height: float | None = None
    row_height: float | None = None
    border_width: float = 0.5
    border_color: Any = (0.0, 0.0, 0.0)
    background_color: Any = None
    header_background_color: Any = None
    header_text_color: Any = None
    header_font_size: float | None = None
    repeat_header: bool = True
    border_widths: Mapping[str, float] | None = None
    border_colors: Mapping[str, Any] | None = None
    auto_column_widths: bool = False
    broken: TableBroken = TableBroken.NONE
    repeating_columns_count: int = 0
    _corner_style: BorderCornerStyle | None = None

    # Aspose.PDF for .NET compatibility properties
    _border: BorderInfo | None = None
    _default_cell_border: BorderInfo | None = None

    @property
    def corner_style(self) -> BorderCornerStyle | None:
        """Get the table corner style.

        Returns the BorderCornerStyle value (None or Round), or None if not set.
        """
        return self._corner_style

    @corner_style.setter
    def corner_style(self, value: BorderCornerStyle | None) -> None:
        """Set the table corner style.

        Args:
            value: BorderCornerStyle.None for straight corners, BorderCornerStyle.Round for rounded corners.
        """
        self._corner_style = value

    def __post_init__(self) -> None:
        if not isinstance(self.auto_column_widths, bool):
            raise PdfValidationException("auto_column_widths must be a boolean")
        self.rows = [
            row if isinstance(row, Row) else Row(list(row)) for row in self.rows
        ]
        if self.column_widths is not None:
            widths = [
                _positive(value, "a column width") for value in self.column_widths
            ]
            if not widths:
                raise PdfValidationException("column_widths names no column")
            self.column_widths = widths
        if self.columns is not None:
            if isinstance(self.columns, bool) or int(self.columns) < 1:
                raise PdfValidationException("columns is a whole number from one")
            self.columns = int(self.columns)
        if self.width is not None:
            self.width = _positive(self.width, "width")
        self.padding = _positive(self.padding, "padding", allow_zero=True)
        self.font_size = _positive(self.font_size, "font_size")
        self.border_width = _positive(
            self.border_width, "border_width", allow_zero=True
        )
        self.border_widths = _border_sides(self.border_widths, "border_widths")
        self.border_colors = _border_sides(self.border_colors, "border_colors")
        if self.line_height is not None:
            self.line_height = _positive(self.line_height, "line_height")
        if self.row_height is not None:
            self.row_height = _positive(self.row_height, "row_height")
        if self.header_font_size is not None:
            self.header_font_size = _positive(self.header_font_size, "header_font_size")
        self.alignment = _alignment(self.alignment, _HORIZONTAL, "alignment") or "left"
        self.vertical_alignment = (
            _alignment(self.vertical_alignment, _VERTICAL, "vertical_alignment")
            or "top"
        )

    # -- building ----------------------------------------------------------

    @classmethod
    def from_csv(
        cls,
        source: str | Path | bytes | bytearray | BinaryIO,
        *,
        encoding: str = "utf-8-sig",
        delimiter: str = ",",
        header: bool = True,
        limits: PdfLoadLimits | None = None,
        **options: Any,
    ) -> Table:
        """Build an editable table from a CSV path, bytes or binary stream.

        The first nonblank record is a header by default. ``header=False``
        keeps it as an ordinary row. All cells remain exact strings, including
        leading zeros, whitespace, empty cells, quotes and embedded newlines.
        Blank or repeated header values are allowed. Blank records are skipped.
        Empty input, unequal row widths and malformed CSV are refused.

        ``options`` are Table constructor settings, including column widths,
        fonts, colors and ``repeat_header``. Rows come only from the CSV.
        Binary streams are read from their current position and left open.
        Parsing finishes before returning and obeys ``limits``. Place the
        result with ``Page.add_table()`` to wrap and paginate its rows.
        """
        from aspose_pdf.engine.csv_import import read_rows, validate_options
        from aspose_pdf.load_limits import _LoadBudget

        if not isinstance(header, bool):
            raise TypeError("header must be a boolean")
        budget = _LoadBudget(limits)
        validate_options(encoding, delimiter)
        table = cls(rows=[], **options)
        for _line_number, row in read_rows(
            source, encoding=encoding, delimiter=delimiter, budget=budget
        ):
            table.add_row(row, header=header and not table.rows)
        if not table.rows:
            raise PdfValidationException("CSV source must contain at least one row")
        return table

    def add_row(
        self,
        cells: Any = (),
        *,
        header: bool = False,
        **options: Any,
    ) -> Row:
        """Append a row and return it.

        *cells* is a sequence of strings or :class:`Cell` objects -- or a
        :class:`Row`, which is appended as it is.
        """
        if isinstance(cells, Row):
            if options or header:
                raise PdfValidationException(
                    "A Row carries its own options; pass one or the other"
                )
            self.rows.append(cells)
            return cells
        if isinstance(cells, (str, bytes)):
            raise PdfValidationException(
                "A row is a sequence of cells; a single string is one cell, so "
                "pass [text]"
            )
        row = Row(list(cells), header=header, **options)
        self.rows.append(row)
        return row

    def add_header_row(self, cells: Any = (), **options: Any) -> Row:
        """Append a row marked as a header -- repeated when the table breaks."""
        return self.add_row(cells, header=True, **options)

    @property
    def border(self) -> BorderInfo | None:
        """Get the table border.

        Returns a BorderInfo instance representing the table's border,
        or None if no border is set.
        """
        return self._border

    @border.setter
    def border(self, value: BorderInfo | None) -> None:
        """Set the table border.

        The BorderInfo's border_width and border_color are extracted and
        applied to the table's border_width and border_color fields.
        """
        if value is None:
            self._border = None
            return
        self._border = value
        # Extract border width and color from BorderInfo and apply to table
        if value.border_width is not None:
            self.border_width = float(value.border_width)
        if value.border_color is not None:
            self.border_color = value.border_color

    @property
    def default_cell_border(self) -> BorderInfo | None:
        """Get the default cell border.

        Returns a BorderInfo instance representing the default border for cells,
        or None if no default border is set.
        """
        return self._default_cell_border

    @default_cell_border.setter
    def default_cell_border(self, value: BorderInfo | None) -> None:
        """Set the default cell border.

        The BorderInfo's border_width and border_color are extracted and
        applied to the default cell border settings.
        """
        if value is None:
            self._default_cell_border = None
            return
        self._default_cell_border = value
        # Extract border width and color from BorderInfo and apply to cells
        # Each cell's border settings will be updated when they're created
        self._default_cell_border_width = value.border_width
        self._default_cell_border_color = value.border_color

    @property
    def column_count(self) -> int:
        """How many columns the table has, from its widths or its widest row."""
        if self.column_widths is not None:
            return len(self.column_widths)
        if self.columns is not None:
            return self.columns
        return max((row.column_count for row in self.rows), default=0)

    def __len__(self) -> int:
        return len(self.rows)

    def __iter__(self):
        return iter(self.rows)

    def __getitem__(self, index: int) -> Row:
        return self.rows[index]

    def __eq__(self, other: object) -> bool:
        """Compare table content, ignoring metadata fields (broken, repeating_columns_count).

        Two Table objects are equal if they have the same rows (content, spanning, alignment,
        styling) and the same configuration that affects how the table is drawn (column widths,
        borders, colors, fonts, etc.). The broken and repeating_columns_count properties are
        metadata for Aspose.PDF for .NET compatibility and do not affect the visual appearance
        or behavior of the table, so they are not included in the comparison.
        """
        if not isinstance(other, Table):
            return NotImplemented
        return (
            self.rows == other.rows
            and self.column_widths == other.column_widths
            and self.columns == other.columns
            and self.width == other.width
            and self.padding == other.padding
            and self.font_name == other.font_name
            and self.font_size == other.font_size
            and self.font == other.font
            and self.text_color == other.text_color
            and self.alignment == other.alignment
            and self.vertical_alignment == other.vertical_alignment
            and self.line_height == other.line_height
            and self.row_height == other.row_height
            and self.border_width == other.border_width
            and self.border_color == other.border_color
            and self.background_color == other.background_color
            and self.header_background_color == other.header_background_color
            and self.header_text_color == other.header_text_color
            and self.header_font_size == other.header_font_size
            and self.repeat_header == other.repeat_header
            and self.border_widths == other.border_widths
            and self.border_colors == other.border_colors
            and self.auto_column_widths == other.auto_column_widths
        )

    def __repr__(self) -> str:
        return f"Table({len(self.rows)} rows, {self.column_count} columns)"
