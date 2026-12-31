from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

from aspose_pdf._page_numbers import page_index
from aspose_pdf.actions import FIELD_TRIGGERS, ActionCollection
from aspose_pdf.engine.cos import (
    PdfDictionary,
    PdfName,
    PdfString,
    decode_pdf_text_string,
)
from aspose_pdf.engine.field_appearance import parse_default_appearance as _parse_da
from aspose_pdf.engine.form_fields import validate_choice_value, validate_top_index
from aspose_pdf.engine.form_validation import FormValidationIssue
from aspose_pdf.exceptions import PdfValidationException

if TYPE_CHECKING:
    from aspose_pdf.document import Document
    from aspose_pdf.load_limits import _LoadBudget


class FieldType(Enum):
    """Type of form field."""

    TEXT = "Text"
    """Text field."""

    CHECKBOX = "Checkbox"
    """Checkbox field."""

    RADIO = "Radio"
    """Radio button field."""

    LISTBOX = "ListBox"
    """List box field."""

    COMBOBOX = "ComboBox"
    """Combo box field."""

    PUSHBUTTON = "PushButton"
    """Push button field."""

    SIGNATURE = "Signature"
    """Digital signature field."""


class FormType(Enum):
    """Type of PDF form."""

    STANDARD = "Standard"
    """Standard AcroForm."""

    DYNAMIC = "Dynamic"
    """Dynamic XFA form."""

    @staticmethod
    def from_string(value: str) -> FormType:
        return FormType(value)


class InvalidFormTypeOperationException(Exception):
    """Exception thrown when an invalid form type operation is attempted."""

    pass


@dataclass(frozen=True)
class FieldWidget:
    """Where one of a field's widgets sits: the page and the rectangle on it."""

    page_index: int | None
    """One-based number of the page, or ``None`` if no page lists the widget."""

    rect: tuple[float, float, float, float]
    """``(x0, y0, x1, y1)`` in default user space, lower-left corner first."""


class Rectangle:
    """A rectangle with x, y, width, height values.

    Used in Aspose.PDF for Python via .NET for specifying widget rectangles.
    In this library, rectangles are represented as tuples (x, y, width, height).
    This class provides compatibility with the reference API.
    """

    __slots__ = ("height", "width", "x", "y")

    def __init__(
        self, x: float, y: float, width: float, height: float, normalize_coordinates: bool = False
    ):
        """Create a rectangle.

        Parameters
        ----------
        x : float
            X-coordinate of the lower-left corner.
        y : float
            Y-coordinate of the lower-left corner.
        width : float
            Width of the rectangle.
        height : float
            Height of the rectangle.
        normalize_coordinates : bool, optional
            This parameter is accepted for compatibility but not used.
            The library always uses standard PDF coordinates.
        """
        self.x = x
        self.y = y
        self.width = width
        self.height = height

    def to_tuple(self) -> tuple[float, float, float, float]:
        """Return the rectangle as a tuple (x, y, width, height)."""
        return (self.x, self.y, self.width, self.height)

    @property
    def llx(self) -> float:
        """Get the X-coordinate of the lower-left corner (same as x)."""
        return self.x

    @llx.setter
    def llx(self, value: float) -> None:
        """Set the X-coordinate of the lower-left corner (same as x)."""
        self.x = float(value)

    @property
    def lly(self) -> float:
        """Get the Y-coordinate of the lower-left corner (same as y)."""
        return self.y

    @lly.setter
    def lly(self, value: float) -> None:
        """Set the Y-coordinate of the lower-left corner (same as y)."""
        self.y = float(value)

    def __repr__(self) -> str:
        return f"Rectangle({self.x}, {self.y}, {self.width}, {self.height})"


# Field flags (ISO 32000-1 tables 221, 226, 228, 230), as bit masks.
_READ_ONLY, _REQUIRED, _NO_EXPORT = 1 << 0, 1 << 1, 1 << 2
_MULTILINE, _PASSWORD, _COMB = 1 << 12, 1 << 13, 1 << 24
_EDIT, _MULTI_SELECT = 1 << 18, 1 << 21


class Field:
    """A field of an interactive form.

    Supports text, checkbox, radio, listbox, combobox, and push-button fields.
    Besides its value, a field reports what its dictionary says, reading an
    inheritable attribute from the nearest ancestor that has it (ISO 32000-1
    table 220), as pdfium, pdf.js, qpdf and MuPDF do.

    A form refresh updates existing instances in place. Removed fields keep
    their last name, value and type for inspection, but can no longer be edited
    or removed again, even if a new field reuses the same name.

    For compatibility with Aspose.PDF for Python via .NET, the constructor also
    accepts a page object to create a field directly on that page. In this case,
    the field name is auto-generated and the field is added to the page's document
    form automatically.
    """

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = (
        "_field_type",
        "_form",
        "_name",
        "_pending_alternate_name",
        "_pending_default_appearance",
        "_pending_mapping_name",
        "_pending_partial_name",
        "_pending_rect",
        "_removed",
        "_value",
    )

    def __init__(
        self,
        arg1: Any = None,
        arg2: Any = None,
        value: Any = None,
        field_type: str | None = None,
        **kwargs: Any,
    ):
        """Create a field.

        The constructor accepts either the library-style (form, name, ...) or
        the reference-style (page, ...) for Aspose.PDF for Python via .NET
        compatibility.

        Parameters
        ----------
        arg1 : Document or Form or Page
            For reference style: Document or Page to place the widget on.
            For library style: Form this field belongs to.
        arg2 : str or Sequence[float] or None
            For reference style with Page: Widget rectangle (x0, y0, x1, y1) or None.
            For library style: Field name.
        value : Any, optional
            Initial field value.
        field_type : str, optional
            Field type override.
        form : Form, optional
            Alternative to positional arg1: Form this field belongs to.
        name : str, optional
            Field name when using library style.

        Raises
        ------
        TypeError
            If the arguments do not match any supported signature.

        Examples
        --------
        Library style::

            field = Field(form, "myfield")

        Library style with value::

            field = Field(form, "myfield", value="test")

        Reference style (page only, auto-generated name, default rect)::

            field = Field(document.pages[1])

        Reference style (page and rectangle)::

            field = Field(document.pages[1], (10, 600, 110, 620))

        Reference style with document::

            field = Field(document)
        """
        from aspose_pdf.document import Document
        from aspose_pdf.pages import Page

        # Extract keyword arguments
        form_kw = kwargs.get("form")
        name_kw = kwargs.get("name")

        # Check for unknown keyword arguments
        allowed_kwargs = {"form", "name"}
        unknown_kwargs = set(kwargs.keys()) - allowed_kwargs
        if unknown_kwargs:
            raise TypeError(
                f"Unknown keyword argument(s): {', '.join(sorted(unknown_kwargs))}. "
                f"Allowed keyword arguments: {', '.join(sorted(allowed_kwargs))}"
            )

        # Detect reference-style with Document as first argument
        if isinstance(arg1, Document):
            if arg2 is not None and not isinstance(arg2, (str, list, tuple)):
                raise TypeError(
                    "When first argument is Document, second argument must be a rectangle "
                    "(sequence of four numbers) or None"
                )
            form = arg1.form
            # page_index would be 1 (default to first page) but is no longer used
            rect = arg2 if isinstance(arg2, (list, tuple)) else None
            field_name = name_kw if name_kw is not None else _generate_field_name(form, self._default_field_type())
            self._pending_rect = rect
        # Detect reference-style: page as first argument
        elif isinstance(arg1, Page):
            page = arg1
            rect = arg2
            # Only accept Page + optional rect, not Page + name (string)
            if isinstance(rect, str):
                raise TypeError(
                    "Page constructor requires (page) or (page, rectangle). "
                    "To create a field with a specific name, use the library-style: "
                    "Field(form, name)"
                )
            form = page._document.form
            field_name = name_kw if name_kw is not None else _generate_field_name(form, self._default_field_type())
            self._pending_rect = rect
        elif form_kw is not None:
            # Library style with form as keyword argument
            if name_kw is None:
                raise TypeError("name is required when form is provided")
            self._form = form_kw
            self._name = name_kw
            self._value = value
            self._field_type = field_type or self._default_field_type()
            self._removed = False
            return
        elif isinstance(arg1, Form):
            # Library style with form as positional argument
            if name_kw is None:
                if not isinstance(arg2, str):
                    raise TypeError(
                        "name is required when form is provided. "
                        "To create a field on a page, pass Page as the first argument."
                    )
                field_name = arg2
            else:
                field_name = name_kw
            # Value defaults to None, not to arg2
            self._form = arg1
            self._name = field_name
            self._value = value
            self._field_type = field_type or self._default_field_type()
            self._removed = False
            return
        else:
            raise TypeError(
                "First argument must be a Document, Page, or Form, or use form=Page(...). "
                f"Got {type(arg1).__name__}"
            )

        # Reference-style: register field without creating widgets
        # Widgets will be added later via add_option (when implemented)
        self._form = form
        self._name = field_name
        self._value = value
        self._field_type = field_type or self._default_field_type()
        self._removed = False
        self._pending_default_appearance = None

    def _default_field_type(self) -> str:
        """Return the default field type for this field class."""
        return "text"

    def _create_field_on_page(
        self,
        form: Form,
        name: str,
        rect: tuple[float, float, float, float],
        page_index: int,
        value: Any,
        field_type: str | None,
    ) -> None:
        """Create a field in the engine with the given parameters."""
        widgets = [{"page_index": page_index, "rect": rect}]
        field_type = field_type or self._default_field_type()

        # For choice fields (listbox, combobox), provide default options
        options = None
        if field_type == "listbox":
            options = [("default", "Default")]
        elif field_type == "combobox":
            options = [("default", "Default")]

        form._document._engine_pdf.create_form_field(
            name, field_type, widgets, value=value, options=options
        )
        form._load_fields()

    @property
    def name(self) -> str:
        """The fully qualified name of the field."""
        return self._name

    @property
    def value(self) -> Any:
        """The value of the field."""
        return self._value

    @value.setter
    def value(self, val: Any):
        """Set the value of the field and update the engine."""
        engine = self._engine()
        try:
            engine.set_field_value(self._name, val)
        except (TypeError, PdfValidationException):
            raise
        except Exception as exc:
            from aspose_pdf.exceptions import AsposePdfException

            raise AsposePdfException(
                f"Failed to set value for field '{self._name}'"
            ) from exc
        self._value = val

    def _set_value_with_map(self, val: Any, field_map: dict[str, tuple[Any, PdfDictionary, Any]]) -> None:
        """Set the value using a pre-built field map for O(1) lookup."""
        engine = self._engine()
        try:
            engine.set_field_value(self._name, val, field_map)
        except (TypeError, PdfValidationException):
            raise
        except Exception as exc:
            from aspose_pdf.exceptions import AsposePdfException

            raise AsposePdfException(
                f"Failed to set value for field '{self._name}'"
            ) from exc
        self._value = val

    @property
    def field_type(self) -> str:
        """The field type, such as ``text``, ``checkbox``, or ``combobox``."""
        return self._field_type

    @property
    def rich_text(self) -> str | None:
        """The text field's inherited XHTML markup (``/RV``), or ``None``.

        Reads string-valued markup even when the RichText flag is unset.
        Stream-valued markup is unsupported. Other field types return ``None``.
        """
        from aspose_pdf.engine.form_rich_text import rich_text_value

        engine = self._engine()
        if self._field_type != "text":
            return None
        return rich_text_value(engine, self._dictionary())

    @rich_text.setter
    def rich_text(self, markup: str | None) -> None:
        """Set well-formed XHTML with a ``<body>`` root and redraw the widgets.

        Enables RichText and derives :attr:`value` from the shared renderer's
        paragraphs and runs. ``None`` disables RichText and keeps the plain
        value. Assigning :attr:`value` also replaces rich text with plain text.
        Password, comb, file-selection and embedded CID fields reject markup.
        The existing rich-text renderer's font and layout limits apply.
        """
        from aspose_pdf.engine.form_rich_text import set_rich_text

        engine = self._engine()
        set_rich_text(engine, self._dictionary(), self._field_type, markup)
        engine.refresh_field_appearance(self._name)
        self._form._load_fields()

    # --- what the field's dictionary says --------------------------------------------

    def _engine(self):
        document = self._form._document
        document._ensure_not_disposed()
        if self._removed:
            raise KeyError(f"Field '{self._name}' is no longer in the form")
        return document._engine_pdf

    def _dictionary(self):
        from aspose_pdf.engine.form_fields import field_dictionary

        field = field_dictionary(self._engine(), self._name)
        if field is None:
            raise KeyError(f"Field '{self._name}' is no longer in the form")
        return field

    def _attribute(self, key: str) -> Any:
        from aspose_pdf.engine.form_fields import field_attribute

        return field_attribute(self._engine(), self._dictionary(), key)

    def _own_text(self, key: str) -> str | None:
        from aspose_pdf.engine.cos import PdfName
        from aspose_pdf.engine.form_fields import text_of

        return text_of(self._engine(), self._dictionary().mapping.get(PdfName(key)))

    def _set_own_text(self, key: str, value: str | None, label: str) -> None:
        from aspose_pdf.engine.cos import PdfName, PdfString

        field = self._dictionary()
        if value is not None and not isinstance(value, str):
            raise TypeError(f"{label} must be a string or None")
        name = PdfName(key)
        if value is None:
            field.mapping.pop(name, None)
        else:
            field.mapping[name] = PdfString(value)

    @property
    def partial_name(self) -> str:
        """The last part of :attr:`name`: the field's own ``/T``."""
        try:
            return self._own_text("T") or ""
        except KeyError:
            # Field doesn't exist in engine yet. Check if we have a pending
            # partial name (set before adding to form). Return empty string by
            # default to match original behavior where _own_text returned "".
            # Also ensure None is converted to empty string (e.g., from
            # partial_name = None before field is added).
            return getattr(self, "_pending_partial_name", "") or ""

    @partial_name.setter
    def partial_name(self, value: str | None) -> None:
        """Set or remove this field's partial name (``/T``)."""
        from aspose_pdf.engine.cos import PdfName, PdfString

        # Check if the field exists in the engine
        try:
            field = self._dictionary()
        except KeyError:
            # Check if field was removed (not just not added yet)
            if self._removed:
                raise
            # Field doesn't exist yet (not added to form). Store the pending
            # partial name and apply it when the field is added.
            self._pending_partial_name = value
            # Update the name immediately for the setter to be useful before add()
            old_name = self._name
            parts = self._name.split(".")
            parts[-1] = value if value is not None else ""
            self._name = ".".join(p for p in parts if p)
            return

        if value is not None and not isinstance(value, str):
            raise TypeError("partial_name must be a string or None")
        name = PdfName("T")
        if value is None:
            field.mapping.pop(name, None)
        else:
            field.mapping[name] = PdfString(value)

        # Update the field's name attribute to reflect the new partial name.
        # The fully qualified name is the parent path + "." + partial_name.
        # Since the field's _name is already the fully qualified name, we
        # replace the last component with the new partial name.
        old_name = self._name
        parts = self._name.split(".")
        parts[-1] = value if value is not None else ""
        new_name = ".".join(p for p in parts if p)
        self._name = new_name

        # Update the form's field map to move the field to the new name key.
        # This ensures the field can be looked up by its new name.
        if old_name != new_name and old_name in self._form._fields:
            del self._form._fields[old_name]
            self._form._fields[new_name] = self

    @property
    def alternate_name(self) -> str | None:
        """The name shown to a user, often as a tooltip (``/TU``); ``None`` if unset."""
        try:
            return self._own_text("TU")
        except KeyError:
            # Field doesn't exist in engine yet. Check if we have a pending
            # alternate name (set before adding to form).
            return getattr(self, "_pending_alternate_name", None)

    @alternate_name.setter
    def alternate_name(self, value: str | None) -> None:
        """Set or remove this field's tooltip (``/TU``)."""
        from aspose_pdf.engine.cos import PdfName, PdfString

        try:
            field = self._dictionary()
        except KeyError:
            # Check if field was removed (not just not added yet)
            if self._removed:
                raise
            # Field doesn't exist yet (not added to form). Store the pending
            # alternate name to apply when the field is added.
            if value is not None and not isinstance(value, str):
                raise TypeError("alternate_name must be a string or None")
            self._pending_alternate_name = value
            return

        if value is not None and not isinstance(value, str):
            raise TypeError("alternate_name must be a string or None")
        name = PdfName("TU")
        if value is None:
            field.mapping.pop(name, None)
        else:
            field.mapping[name] = PdfString(value)

    @property
    def mapping_name(self) -> str | None:
        """The name used when the form is exported (``/TM``); ``None`` if unset."""
        try:
            return self._own_text("TM")
        except KeyError:
            # Field doesn't exist in engine yet. Check if we have a pending
            # mapping name (set before adding to form).
            return getattr(self, "_pending_mapping_name", None)

    @mapping_name.setter
    def mapping_name(self, value: str | None) -> None:
        """Set or remove this field's export mapping name (``/TM``)."""
        from aspose_pdf.engine.cos import PdfName, PdfString

        try:
            field = self._dictionary()
        except KeyError:
            # Check if field was removed (not just not added yet)
            if self._removed:
                raise
            # Field doesn't exist yet (not added to form). Store the pending
            # mapping name to apply when the field is added.
            if value is not None and not isinstance(value, str):
                raise TypeError("mapping_name must be a string or None")
            self._pending_mapping_name = value
            return

        if value is not None and not isinstance(value, str):
            raise TypeError("mapping_name must be a string or None")
        name = PdfName("TM")
        if value is None:
            field.mapping.pop(name, None)
        else:
            field.mapping[name] = PdfString(value)

    @property
    def flags(self) -> int:
        """The field flags (``/Ff``), inherited when the field has none."""
        from aspose_pdf.engine.cos import PdfNumber

        value = self._attribute("Ff")
        return int(value.value) if isinstance(value, PdfNumber) else 0

    def _set_flag(self, mask: int, on: bool) -> None:
        from aspose_pdf.engine.cos import PdfName, PdfNumber

        if not isinstance(on, bool):
            raise TypeError("a field flag is set with a boolean")
        flags = (self.flags | mask) if on else (self.flags & ~mask)
        # Written on the field itself, from the value it had inherited, so
        # its siblings under the same parent are not changed with it.
        self._dictionary().mapping[PdfName("Ff")] = PdfNumber(flags)

    @property
    def read_only(self) -> bool:
        """Whether the user may not change the field (flag bit 1)."""
        return bool(self.flags & _READ_ONLY)

    @read_only.setter
    def read_only(self, value: bool) -> None:
        self._set_flag(_READ_ONLY, value)

    @property
    def required(self) -> bool:
        """Whether the field must have a value when the form is submitted (bit 2)."""
        return bool(self.flags & _REQUIRED)

    @required.setter
    def required(self, value: bool) -> None:
        self._set_flag(_REQUIRED, value)

    @property
    def no_export(self) -> bool:
        """Whether the field is left out when the form is submitted (bit 3)."""
        return bool(self.flags & _NO_EXPORT)

    @no_export.setter
    def no_export(self, value: bool) -> None:
        self._set_flag(_NO_EXPORT, value)

    @property
    def default_value(self) -> Any:
        """The value a reset restores (``/DV``), in the same form as :attr:`value`."""
        from aspose_pdf.engine.form_fields import form_value

        engine = self._engine()
        return form_value(engine._resolve, engine._load_budget, self._attribute("DV"), self._field_type)

    @default_value.setter
    def default_value(self, value: Any) -> None:
        """Set a typed reset default; ``None`` overrides an inherited default with empty."""
        self._set_parameter("default_value", value)

    def _set_parameter(self, name: str, value: Any) -> None:
        from aspose_pdf.engine.form_field_edit import set_parameter

        engine = self._engine()
        set_parameter(engine, self._dictionary(), self._field_type, name, value)
        if name != "default_value":
            engine.refresh_field_appearance(self._name)
        self._form._load_fields()

    @property
    def alignment(self) -> str | None:
        """Effective ``left``, ``center`` or ``right`` text alignment (``/Q``).

        Text and choice fields inherit from the nearest field ancestor, then
        the AcroForm default; absent settings mean left. Other types return
        ``None``. Explicit rich-text paragraph styles can override this default.
        """
        from aspose_pdf.engine.form_fields import field_quadding

        if self._field_type not in ("text", "listbox", "combobox"):
            return None
        return ("left", "center", "right")[
            field_quadding(self._engine(), self._dictionary())
        ]

    @alignment.setter
    def alignment(self, value: str | int | None) -> None:
        """Set alignment and refresh this field's widgets without changing values.

        Accepts the same names and numbers (0, 1, 2) as form factories.
        ``None`` clears local overrides and restores inherited alignment.
        Changes requiring a CID appearance rebuild are refused before editing.
        """
        self._set_parameter("alignment", value)

    @property
    def max_length(self) -> int | None:
        """The most characters a text field takes (``/MaxLen``); ``None`` if unlimited."""
        from aspose_pdf.engine.cos import PdfNumber

        if self._field_type != "text":
            return None
        value = self._attribute("MaxLen")
        if isinstance(value, PdfNumber) and float(value.value).is_integer():
            return int(value.value)
        return None

    @max_length.setter
    def max_length(self, value: int | None) -> None:
        """Set the viewer input limit; ``None`` removes the local override."""
        self._set_parameter("max_length", value)

    @property
    def max_len(self) -> int | None:
        """Alias for :attr:`max_length` for Aspose.PDF for Python via .NET compatibility."""
        return self.max_length

    @max_len.setter
    def max_len(self, value: int | None) -> None:
        """Alias for :attr:`max_length` setter for Aspose.PDF for Python via .NET compatibility."""
        self.max_length = value

    def _text_flag(self, mask: int) -> bool:
        return self._field_type == "text" and bool(self.flags & mask)

    @property
    def multiline(self) -> bool:
        """Whether a text field takes several lines (bit 13)."""
        return self._text_flag(_MULTILINE)

    @multiline.setter
    def multiline(self, value: bool) -> None:
        self._set_parameter("multiline", value)

    @property
    def password(self) -> bool:
        """Whether a text field hides what is typed (bit 14)."""
        return self._text_flag(_PASSWORD)

    @password.setter
    def password(self, value: bool) -> None:
        self._set_parameter("password", value)

    @property
    def comb(self) -> bool:
        """Whether a text field spaces its characters into ``max_length`` cells (bit 25)."""
        return self._text_flag(_COMB)

    @comb.setter
    def comb(self, value: bool) -> None:
        self._set_parameter("comb", value)

    @property
    def options(self) -> list[tuple[str, str]]:
        """A choice field's options as ``(export value, display text)`` pairs.

        An option given as one string is both. Other fields have none.
        """
        from aspose_pdf.engine.cos import PdfArray
        from aspose_pdf.engine.form_fields import text_of

        if self._field_type not in ("listbox", "combobox"):
            return []
        engine = self._engine()
        items = self._attribute("Opt")
        pairs: list[tuple[str, str]] = []
        for item in items.items if isinstance(items, PdfArray) else ():
            item = engine._resolve(item)
            if isinstance(item, PdfArray) and len(item.items) >= 2:
                export, display = text_of(engine, item.items[0]), text_of(engine, item.items[1])
                if export is not None and display is not None:
                    pairs.append((export, display))
                continue
            text = text_of(engine, item)
            if text is not None:
                pairs.append((text, text))
        return pairs

    @options.setter
    def options(self, value: Iterable[str | tuple[str, str]]) -> None:
        """Replace choices while preserving valid current and default selections."""
        self._set_parameter("options", value)

    @property
    def top_index(self) -> int | None:
        """The list box's zero-based first visible option (``/TI``), defaulting to 0.

        Other field types return ``None``. Reads the nearest field override;
        malformed or out-of-range stored indices raise ``PdfValidationException``.
        """
        from aspose_pdf.engine.form_fields import list_box_top_index

        if self._field_type != "listbox":
            return None
        return list_box_top_index(self._engine(), self._dictionary(), len(self.options))

    @top_index.setter
    def top_index(self, value: int | None) -> None:
        """Scroll to an option and redraw every widget without changing selections.

        Indices start at zero and must fit the current option list. ``None``
        removes the local override, normally restoring zero. The existing
        appearance-generation font and resource limits apply.
        """
        self._set_parameter("top_index", value)

    @property
    def multi_select(self) -> bool:
        """Whether a list box lets several options be selected (bit 22)."""
        return self._field_type == "listbox" and bool(self.flags & _MULTI_SELECT)

    @multi_select.setter
    def multi_select(self, value: bool) -> None:
        self._set_parameter("multi_select", value)

    @property
    def editable(self) -> bool:
        """Whether a combo box takes text that is not one of its options (bit 19)."""
        return self._field_type == "combobox" and bool(self.flags & _EDIT)

    @editable.setter
    def editable(self, value: bool) -> None:
        self._set_parameter("editable", value)

    @property
    def export_values(self) -> list[str]:
        """The on state of each widget of a check box or radio button, in widget order."""
        from aspose_pdf.engine.form_fields import on_states

        if self._field_type not in ("checkbox", "radio"):
            return []
        return on_states(self._engine(), self._dictionary())

    # -- how it looks (/MK, /BS, /DA) --------------------------------------

    def _appearance(self) -> dict[str, Any]:
        return self._engine().get_field_appearance(self._name)

    def _set_appearance(self, **options: Any) -> None:
        self._engine().set_field_appearance(self._name, **options)

    @property
    def border_color(self) -> tuple[float, ...] | None:
        """The colour of the widget's border (``/MK /BC``), or ``None``.

        Read the way every colour in the package is -- grey, RGB or CMYK, a
        ``"#rrggbb"`` string, or an :class:`~aspose_pdf.color.Color` -- and
        ``None`` removes the entry, which is a field with no border drawn.
        :meth:`Form.generate_appearances` draws what these entries say.
        """
        return self._appearance()["border_color"]

    @border_color.setter
    def border_color(self, value: Any) -> None:
        self._set_appearance(border_color=value)

    @property
    def background_color(self) -> tuple[float, ...] | None:
        """The colour behind the widget (``/MK /BG``), or ``None`` for none."""
        return self._appearance()["background_color"]

    @background_color.setter
    def background_color(self, value: Any) -> None:
        self._set_appearance(background_color=value)

    @property
    def border_width(self) -> float | None:
        """The width of the widget's border in points (``/BS /W``)."""
        return self._appearance()["border_width"]

    @border_width.setter
    def border_width(self, value: float | None) -> None:
        self._set_appearance(border_width=value)

    @property
    def border_style(self) -> str | None:
        """The widget's border style (``/BS /S``): ``S``, ``D``, ``B``, ``I``, ``U``.

        Assigning takes the word as well as the letter: ``"solid"``, ``"dashed"``,
        ``"beveled"``, ``"inset"``, ``"underline"``.
        """
        return self._appearance()["border_style"]

    @border_style.setter
    def border_style(self, value: str | None) -> None:
        self._set_appearance(border_style=value)

    @property
    def rotation(self) -> int | None:
        """How far the widget's content is turned inside its rectangle (``/MK /R``).

        A multiple of 90, counter-clockwise. The rectangle does not move; what is
        drawn in it does, which is how a field reads sideways on a rotated page.
        """
        return self._appearance()["rotation"]

    @rotation.setter
    def rotation(self, value: int | None) -> None:
        self._set_appearance(rotation=value)

    @property
    def text_color(self) -> tuple[float, ...] | None:
        """The colour the value is drawn in, from the field's ``/DA``."""
        return self._appearance()["text_color"]

    @text_color.setter
    def text_color(self, value: Any) -> None:
        self._set_appearance(text_color=value)

    @property
    def font_size(self) -> float | None:
        """The size the value is drawn at, from ``/DA``; ``0`` means auto.

        Auto-size is what ISO 32000-1 12.7.3.3 calls a size of 0: the appearance
        generator picks a size that fits the widget's height, which is what makes
        a one-line field readable whatever it was drawn at.
        """
        return self._appearance()["font_size"]

    @font_size.setter
    def font_size(self, value: float | None) -> None:
        self._set_appearance(font_size=value)

    def set_appearance(self, **options: Any) -> Field:
        """Set several appearance entries at once, and return the field.

        Takes the same names as the properties above. Only what is passed is
        touched, so a background can be set without disturbing a border.
        """
        allowed = {
            "border_color",
            "background_color",
            "border_width",
            "border_style",
            "rotation",
            "text_color",
            "font_size",
        }
        unknown = set(options) - allowed
        if unknown:
            raise TypeError(
                "Unknown appearance options: " + ", ".join(sorted(unknown))
            )
        self._set_appearance(**options)
        return self


    def clear_value(self) -> Field:
        """Reset the field's value to its default and return the field.

        Sets :attr:`value` to :attr:`default_value`. Does not modify
        :attr:`default_value` or :attr:`actions`. Returns ``self`` to allow
        method chaining. If the field has no widgets, the value is still
        cleared but no appearance updates occur.

        For removed fields (those without widgets in the form), the value is
        updated in memory without raising an error.
        """
        from aspose_pdf.engine.cos import PdfName

        # Read the default value, which may fail for removed fields
        # In that case, just set _value to None (the default for "no default")
        try:
            default_value = self.default_value
        except KeyError:
            default_value = None

        # Try to update the PDF, but don't fail if the field is removed
        try:
            engine = self._engine()
            dictionary = self._dictionary()
            pdf_value = engine._value_to_pdf(dictionary, default_value)
            if pdf_value is not None:
                dictionary.mapping[PdfName("V")] = pdf_value
            else:
                dictionary.mapping.pop(PdfName("V"), None)
        except KeyError:
            # Field has been removed from the form; just update the in-memory value
            pass
        self._value = default_value
        return self

    # -- what it does (/AA, /A) --------------------------------------------

    @property
    def actions(self) -> ActionCollection:
        """What the field does when something happens to it (``/AA``, ``/A``).

        A mapping of trigger to :class:`~aspose_pdf.interactive.Action`::

            field.actions["validate"] = JavaScriptAction("event.rc = ...")
            field.actions["format"] = JavaScriptAction("...")
            field.actions["mouse_up"] = JavaScriptAction("...")

        ``keystroke``, ``format``, ``validate`` and ``calculate`` are written on
        the **field**, where a viewer looks for the handling of a value; the mouse
        and focus triggers go on each **widget**, which is what a pointer reaches.
        ``A``, the widget's activation action, is in the same mapping.
        """
        return ActionCollection(
            {**FIELD_TRIGGERS, "A": "A"},
            lambda: self._engine().get_field_actions(self._name),
            lambda key, action: self._engine().set_field_action(
                self._name, key, action
            ),
            "field",
        )

    @property
    def widgets(self) -> list[FieldWidget]:
        """Each place the field appears: page and rectangle, one per widget."""
        from aspose_pdf.engine.form_fields import field_widgets

        return [
            FieldWidget(None if page is None else page + 1, rect)
            for page, rect in field_widgets(self._engine(), self._dictionary())
        ]

    @property
    def page_index(self) -> int | None:
        """The page of the field's first widget, or ``None`` without one."""
        widgets = self.widgets
        return widgets[0].page_index if widgets else None

    @property
    def rect(self) -> tuple[float, float, float, float] | None:
        """The first widget's rectangle; assign to move or resize it on its page.

        Returns ``None`` without a widget. See :meth:`set_widget_rect` for
        coordinates, validation and appearance scaling.
        """
        widgets = self.widgets
        return widgets[0].rect if widgets else None

    @rect.setter
    def rect(self, value: Sequence[float]) -> None:
        self.set_widget_rect(value)

    def set_widget_rect(
        self, rect: Sequence[float], *, widget_index: int = 0
    ) -> Field:
        """Move or resize a widget on its current page and return this field.

        ``widget_index`` is a zero-based index into :attr:`widgets`; negative
        or out-of-range values raise ``IndexError``. ``rect`` is a list or tuple of
        four finite coordinates ``(x0, y0, x1, y1)`` in unrotated default user
        space, with positive width and height. Invalid rectangles raise
        :class:`~aspose_pdf.exceptions.PdfValidationException` before any edit.

        Existing appearances and button states are preserved. Viewers scale
        appearances to fit the new rectangle; text is not reflowed. No page or
        appearance content is decoded, and other widgets keep their geometry.
        A widget with no page remains unplaced. :class:`FieldWidget` objects
        obtained earlier remain immutable snapshots.
        """
        from aspose_pdf.engine.form_field_edit import set_widget_rect

        engine = self._engine()
        set_widget_rect(engine, self._dictionary(), rect, widget_index)
        return self

    def remove(self) -> Field:
        """Remove this field and all of its widgets from the form."""
        self._engine()
        return self._form.remove_field(self._name)

    def __repr__(self) -> str:
        return f"Field(name='{self._name}', value='{self._value}', type='{self._field_type}')"

    def _get_rect_for_add_option(self) -> tuple[float, float, float, float]:
        """Get rectangle for add_option when field doesn't exist in engine.

        Handles both tuple and Rectangle object (for .NET compatibility).
        Returns a 4-tuple of coordinates.
        """
        from aspose_pdf.forms import Rectangle

        if self._pending_rect is not None:
            if isinstance(self._pending_rect, Rectangle):
                return self._pending_rect.to_tuple()
            return tuple(self._pending_rect)
        # Default rect for reference-style constructor without rect
        return (10, 600, 110, 620)

    def _add_option_create_field(self, field_type: str, option_name: str) -> None:
        """Create a new field in engine for add_option when field doesn't exist.

        This helper method is shared between ListBoxField and ComboBoxField
        to avoid code duplication.
        """
        rect = self._get_rect_for_add_option()
        widgets = [{"page_index": 0, "rect": rect}]
        options = [(option_name, option_name)]
        self._form._document._engine_pdf.create_form_field(
            self._name, field_type, widgets, value=None, options=options
        )
        # Apply pending attributes that were set before the field was created
        if hasattr(self, "_pending_alternate_name"):
            self.alternate_name = self._pending_alternate_name
            delattr(self, "_pending_alternate_name")
        if hasattr(self, "_pending_mapping_name"):
            self.mapping_name = self._pending_mapping_name
            delattr(self, "_pending_mapping_name")
        if hasattr(self, "_pending_partial_name"):
            self.partial_name = self._pending_partial_name
            delattr(self, "_pending_partial_name")

    @property
    def default_appearance(self) -> Any:
        """The field's default appearance (``/DA``), as a ``DefaultAppearance`` object.

        Read the field's appearance string and return it as a
        :class:`~aspose_pdf.annotations.DefaultAppearance` with the font name,
        size and color parsed from the ``/DA``. Assign a ``DefaultAppearance``
        object to update the field's appearance string.

        For compatibility with Aspose.PDF for Python via .NET where code written
        for the reference (e.g., ``field.default_appearance = DefaultAppearance(font, 10, color)``)
        can now run unchanged.

        Returns
        -------
        DefaultAppearance
            An object with ``font_name``, ``font_size``, and ``text_color``
            properties parsed from the field's ``/DA`` entry.

        Raises
        ------
        TypeError
            If assigned a value that is not a DefaultAppearance object.

        Examples
        --------
        Read the current appearance::

            da = field.default_appearance
            print(da.font_name, da.font_size, da.text_color)

        Set a new appearance::

            from aspose_pdf.annotations import DefaultAppearance
            from aspose_pdf.color import Color
            field.default_appearance = DefaultAppearance("Helv", 12, Color.black.to_rgb())
        """
        from aspose_pdf.annotations import DefaultAppearance

        # If field doesn't exist in engine and we have a pending appearance,
        # return that instead of trying to read from the engine
        if hasattr(self, "_pending_default_appearance") and self._pending_default_appearance is not None:
            return self._pending_default_appearance

        # Get the raw DA string from the engine
        try:
            da_raw = self._engine()._resolve(self._dictionary().mapping.get(PdfName("DA")))
        except KeyError:
            # Field doesn't exist - return default
            da_str = "/Helv 12 Tf 0 g"
        else:
            if isinstance(da_raw, PdfString):
                da_str = decode_pdf_text_string(da_raw)
            else:
                da_str = "/Helv 12 Tf 0 g"

        # Parse using field_appearance.parse_default_appearance
        resource, size, colour = _parse_da(da_str)

        # Parse the color components from the colour operator
        tokens = colour.split()
        text_color: tuple[float, ...] | None = None
        if len(tokens) >= 2:
            try:
                text_color = tuple(float(item) for item in tokens[:-1])
            except ValueError:
                text_color = None

        return DefaultAppearance(resource, size, text_color)

    @default_appearance.setter
    def default_appearance(self, value: Any) -> None:
        """Set the field's default appearance.

        Parameters
        ----------
        value : DefaultAppearance
            A DefaultAppearance object with font_name, font_size, and text_color.

        Raises
        ------
        TypeError
            If value is not a DefaultAppearance object.
        """
        from aspose_pdf.annotations import DefaultAppearance

        if not isinstance(value, DefaultAppearance):
            raise TypeError(
                f"default_appearance must be a DefaultAppearance, got {type(value).__name__}"
            )

        # Check if the field exists in the engine (is in the AcroForm)
        # If not, store the value as pending to be applied later
        engine = self._engine()
        try:
            # Try to get the field dictionary
            from aspose_pdf.engine.form_fields import field_dictionary
            field = field_dictionary(engine, self._name)
            if field is None:
                # Field doesn't exist yet - store as pending
                self._pending_default_appearance = value
                return
        except (KeyError, AttributeError):
            # Field doesn't exist - store as pending
            self._pending_default_appearance = value
            return

        # Field exists - set the appearance immediately
        engine.set_field_appearance(
            self._name,
            font_name=value.font_name,
            font_size=value.font_size,
            text_color=value.text_color,
        )


# --- Field type subclasses for API compatibility with Aspose.PDF for Python via .NET ---


class TextBoxField(Field):
    """A text input field (text box).

    This is an alias for :class:`Field` when :attr:`Field.field_type` is ``"text"``.
    Use :func:`isinstance` to check if a field is a text field::

        if isinstance(field, TextBoxField):
            print(f"Max length: {field.max_len}")

    For compatibility with Aspose.PDF for Python via .NET, the constructor also
    accepts a page object to create a field directly on that page::

        field = TextBoxField(document.pages[1], (10, 600, 110, 620))
    """

    __slots__ = ()

    def _default_field_type(self) -> str:
        return "text"


class CheckBoxField(Field):
    """A check box field.

    This is an alias for :class:`Field` when :attr:`Field.field_type` is ``"checkbox"``.

    For compatibility with Aspose.PDF for Python via .NET, the constructor also
    accepts a page object to create a field directly on that page::

        field = CheckBoxField(document.pages[1], (10, 600, 30, 620))
    """

    __slots__ = ()

    def _default_field_type(self) -> str:
        return "checkbox"


class RadioButtonField(Field):
    """A radio button field.

    This is an alias for :class:`Field` when :attr:`Field.field_type` is ``"radio"``.

    For compatibility with Aspose.PDF for Python via .NET, the constructor also
    accepts a page object to create a field directly on that page::

        field = RadioButtonField(document.pages[1])

    Methods
    -------
    add_option(value, rect)
        Add a radio button option to this field with the given value and position.
    """

    __slots__ = ("_pending_options",)

    def _default_field_type(self) -> str:
        return "radio"

    def add_option(self, value: str, rect: Any) -> None:
        """Add a radio button option to this field.

        Parameters
        ----------
        value : str
            The value of the radio button option.
        rect : sequence of float or Rectangle
            The widget rectangle (x0, y0, x1, y1) or a Rectangle object.

        Examples
        --------
        >>> field = RadioButtonField(document.pages[1])
        >>> field.add_option("Option 1", (100, 640, 120, 680))
        """
        from aspose_pdf.forms import Rectangle

        # Normalize rect to tuple
        if isinstance(rect, Rectangle):
            rect = rect.to_tuple()
        rect = tuple(rect)

        # Initialize pending options if not already done
        if not hasattr(self, "_pending_options"):
            object.__setattr__(self, "_pending_options", [])

        self._pending_options.append((value, rect))

        # Check if field exists in engine
        try:
            field_dict = self._dictionary()
            has_field = field_dict is not None
        except KeyError:
            has_field = False

        if not has_field:
            # Field not in engine yet; create it with all pending options
            self._create_radio_field_with_pending_options()
            return

        # Field exists - add the widget
        self._add_pending_option_to_engine(value, rect)

        # Reload fields to ensure the field is tracked
        self._form._load_fields()

    def _create_radio_field_with_pending_options(self) -> None:
        """Create a radio button field in the engine with all pending options."""
        pending = self._get_pending_options()
        if not pending:
            return

        # Determine page index from the first rect's page
        page_index = 0
        if hasattr(self, "_pending_page_index"):
            page_index = self._pending_page_index

        # Create widgets for all pending options
        widgets = []
        for value, r in pending:
            widgets.append({
                "page_index": page_index,
                "rect": r,
                "export_value": value,
            })

        # Get default appearance for radio buttons
        default_appearance = "/Helv 12 Tf 0 g"

        # Sanitize the value for the first option (used as the initial selection)
        import re
        state_name = str(pending[0][0])
        state_name = re.sub(r"[^A-Za-z0-9_.-]", "_", state_name)

        # Create the field
        self._form._document._engine_pdf.create_form_field(
            self._name,
            "radio",
            widgets,
            value=state_name,  # Use sanitized value as the initial selection
            flags=1 << 15,  # Radio button flag
            default_appearance=default_appearance,
        )
        self._form._load_fields()
        # Update the local _value to match the engine value
        object.__setattr__(self, "_value", state_name)

    def _get_pending_options(self) -> list[tuple[str, tuple[float, float, float, float]]]:
        """Get pending options to be added to the field."""
        return getattr(self, "_pending_options", [])

    def _add_pending_option_to_engine(self, value: str, rect: tuple[float, float, float, float]) -> None:
        """Add a widget for a radio button option to an existing field in the engine."""
        self._form._document._engine_pdf._add_radio_option(self._name, value, rect)

    def _get_pending_options(self) -> list[tuple[str, tuple[float, float, float, float]]]:
        """Get pending options to be added to the field."""
        return getattr(self, "_pending_options", [])


class ListBoxField(Field):
    """A list box field.

    This is an alias for :class:`Field` when :attr:`Field.field_type` is ``"listbox"``.

    For compatibility with Aspose.PDF for Python via .NET, the constructor also
    accepts a page object to create a field directly on that page::

        field = ListBoxField(document.pages[1], (10, 600, 110, 620))
    """

    __slots__ = ()

    def _default_field_type(self) -> str:
        return "listbox"

    @property
    def selected(self) -> Any:
        """The currently selected option's export value, or ``None``.

        For compatibility with Aspose.PDF for Python via .NET.
        """
        return self.value

    @selected.setter
    def selected(self, val: Any) -> None:
        """Set the currently selected option by export value or index.

        For compatibility with Aspose.PDF for Python via .NET. Accepts either
        a string (export value) or an integer (zero-based index).
        """
        if isinstance(val, int):
            options = self.options
            if 0 <= val < len(options):
                val = options[val][0]  # Get export value at that index
            else:
                val = None
        self.value = val

    def add_option(self, option_name: str) -> None:
        """Add a new option to the list box.

        Parameters
        ----------
        option_name : str
            The name of the option to add. The option's export value and display
            text will both be set to this value.

        Examples
        --------
        >>> field = ListBoxField(document.pages[1])
        >>> field.add_option("Option 1")
        >>> field.add_option("Option 2")
        """
        try:
            current_options = list(self.options)
        except KeyError:
            self._add_option_create_field("listbox", option_name)
            return
        current_options.append(option_name)
        self.options = current_options

    def find_option_index(self, option_name: str) -> int | None:
        """Return the zero-based index of the option with the given export value.

        Parameters
        ----------
        option_name : str
            The export value to search for.

        Returns
        -------
        int | None
            The zero-based index if found, or ``None`` if no option has this export value.

        Examples
        --------
        >>> field = ListBoxField(document.pages[1])
        >>> field.add_option("Option 1")
        >>> field.add_option("Option 2")
        >>> field.find_option_index("Option 1")
        0
        """
        try:
            for idx, (export, _) in enumerate(self.options):
                if export == option_name:
                    return idx
            return None
        except KeyError:
            return None


class ComboBoxField(Field):
    """A combo box field.

    This is an alias for :class:`Field` when :attr:`Field.field_type` is ``"combobox"``.

    For compatibility with Aspose.PDF for Python via .NET, the constructor also
    accepts a page object to create a field directly on that page::

        field = ComboBoxField(document.pages[1], (10, 600, 110, 620))
    """

    __slots__ = ()

    def _default_field_type(self) -> str:
        return "combobox"

    @property
    def selected(self) -> Any:
        """The currently selected option's export value, or ``None``.

        For compatibility with Aspose.PDF for Python via .NET.
        """
        return self.value

    @selected.setter
    def selected(self, val: Any) -> None:
        """Set the currently selected option by export value or index.

        For compatibility with Aspose.PDF for Python via .NET. Accepts either
        a string (export value) or an integer (zero-based index).
        """
        if isinstance(val, int):
            options = self.options
            if 0 <= val < len(options):
                val = options[val][0]  # Get export value at that index
            else:
                val = None
        self.value = val

    def add_option(self, option_name: str) -> None:
        """Add a new option to the combo box.

        Parameters
        ----------
        option_name : str
            The name of the option to add. The option's export value and display
            text will both be set to this value.

        Examples
        --------
        >>> field = ComboBoxField(document.pages[1])
        >>> field.add_option("Red")
        >>> field.add_option("Green")
        >>> field.add_option("Blue")
        """
        try:
            current_options = list(self.options)
        except KeyError:
            self._add_option_create_field("combobox", option_name)
            return
        current_options.append(option_name)
        self.options = current_options

    def find_option_index(self, option_name: str) -> int | None:
        """Return the zero-based index of the option with the given export value.

        Parameters
        ----------
        option_name : str
            The export value to search for.

        Returns
        -------
        int | None
            The zero-based index if found, or ``None`` if no option has this export value.

        Examples
        --------
        >>> field = ComboBoxField(document.pages[1])
        >>> field.add_option("Red")
        >>> field.add_option("Green")
        >>> field.add_option("Blue")
        >>> field.find_option_index("Green")
        1
        >>> field.find_option_index("Yellow") is None
        True
        """
        try:
            for idx, (export, _) in enumerate(self.options):
                if export == option_name:
                    return idx
            return None
        except KeyError:
            return None


class PushButtonField(Field):
    """A push button field.

    This is an alias for :class:`Field` when :attr:`Field.field_type` is ``"pushbutton"``.

    For compatibility with Aspose.PDF for Python via .NET, the constructor also
    accepts a page object to create a field directly on that page::

        field = PushButtonField(document.pages[1], (10, 600, 110, 620))
    """

    __slots__ = ()

    def _default_field_type(self) -> str:
        return "pushbutton"


class SignatureField(Field):
    """A digital signature field.

    This is an alias for :class:`Field` when :attr:`Field.field_type` is ``"signature"``.

    For compatibility with Aspose.PDF for Python via .NET, the constructor also
    accepts a page object to create a field directly on that page::

        field = SignatureField(document.pages[1], (10, 600, 110, 620))
    """

    __slots__ = ()

    def _default_field_type(self) -> str:
        return "signature"


def _generate_field_name(form: Form, field_type: str) -> str:
    """Generate a unique field name based on type and count."""
    engine = form._document._engine_pdf
    existing = set(engine.get_form_fields().keys())

    counter = 1
    while True:
        name = f"{field_type}_{counter}"
        if name not in existing:
            return name
        counter += 1


class Form:
    """Represents an interactive form (AcroForm) within a PDF document."""

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = ("_document", "_fields")


    def __init__(self, document: Document):
        self._document = document
        self._fields: dict[str, Field] = {}
        self._load_fields()

    @staticmethod
    def _field_class(field_type: str) -> type[Field]:
        """Return the Field subclass for the given field type."""
        if field_type == "text":
            return TextBoxField
        if field_type == "checkbox":
            return CheckBoxField
        if field_type == "radio":
            return RadioButtonField
        if field_type == "listbox":
            return ListBoxField
        if field_type == "combobox":
            return ComboBoxField
        if field_type == "pushbutton":
            return PushButtonField
        if field_type == "signature":
            return SignatureField
        return Field

    def _load_fields(self):
        """Refresh existing field objects and detach fields removed from the engine."""
        if not self._document or not self._document._engine_pdf:
            return

        raw_fields = self._document._engine_pdf.get_form_fields()
        fields: dict[str, Field] = {}
        for name, data in raw_fields.items():
            if isinstance(data, dict) and "value" in data:
                val = data["value"]
                ftype = data.get("type", "text")
            else:
                val = data
                ftype = "text"
            field_class = self._field_class(ftype)
            field = self._fields.get(name)
            if field is None or field._removed:
                field = field_class(self, name, val, field_type=ftype)
            else:
                field._value = val
                field._field_type = ftype or "text"
            fields[name] = field
        for name, field in self._fields.items():
            if name not in fields:
                field._removed = True
        self._fields = fields

    def __getitem__(self, name: int | str) -> Field:
        if isinstance(name, int):
            fields = self.fields
            if not fields:
                raise KeyError("Form has no fields")
            # Support negative indexing like Python lists
            return fields[name]
        if name not in self._fields:
            # Try reloading in case fields were added or names changed
            self._load_fields()
            if name not in self._fields:
                raise KeyError(f"Field '{name}' not found")
        return self._fields[name]

    def __len__(self) -> int:
        return len(self._fields)

    @property
    def fields(self) -> list[Field]:
        """A list of all fields in the form."""
        return list(self._fields.values())

    @property
    def field_names(self) -> list[str]:
        """A list of all field names in the form.

        Returns a new list on each call; modifying it does not affect the form.
        Returns an empty list when no fields exist. Names are identical to
        ``field.name`` for each :class:`Field` in :attr:`fields`.
        """
        return [field.name for field in self.fields]

    @property
    def document(self) -> Document:
        """The document that this form belongs to.

        Returns the exact :class:`~aspose_pdf.Document` instance that was passed
        to the :class:`~aspose_pdf.Form` constructor. The property is read-only.
        """
        return self._document

    def __iter__(self) -> Iterator[Field]:
        return iter(self._fields.values())

    def __contains__(self, key: object) -> bool:
        """Whether a key refers to a field in this form.

        Accepts string field names and integer indices:

        - ``key in form`` returns ``True`` if ``key`` is a field name.
        - ``key in form`` returns ``True`` if ``key`` is an integer index
          within the range of field positions (supports negative indices).

        Out-of-range integer indices and non-string/non-integer keys return ``False``.

        Example
        -------
        ::

            "field.name" in document.form    # True if the field exists
            0 in document.form               # True if there is at least one field
            -1 in document.form              # True if there is at least one field
            999 in document.form             # False (out of range)
        """
        if isinstance(key, str):
            return key in self._fields
        if isinstance(key, int):
            try:
                _ = self.fields[key]
                return True
            except IndexError:
                return False
        return False

    def add(self, field: Field, page_index: int | None = None) -> None:
        """Add a field created with the reference-style constructor to the form.

        This method creates the field in the engine if it hasn't been created yet
        (for fields created via ``Field(page, rectangle)``) and adds it to the
        AcroForm. For fields created with the library-style constructor
        (``Field(form, name)``), this method does nothing since the field is
        already in the form.

        Parameters
        ----------
        field : Field
            The field to add to the form.
        page_index : int, optional
            The one-based page index where the field's widget should appear.
            Required for fields created with a page but no rectangle.

        Raises
        ------
        TypeError
            If field is not a Field instance.
        PdfValidationException
            If the field cannot be added (e.g., missing rectangle, invalid page).

        Examples
        --------
        Create and add a field::

            field = TextBoxField(document.pages[1], (10, 600, 110, 620))
            field.partial_name = "myfield"
            document.form.add(field)

        """
        if not isinstance(field, Field):
            raise TypeError(f"field must be a Field instance, got {type(field).__name__}")

        # If the field already exists in the engine, nothing to do
        try:
            from aspose_pdf.engine.form_fields import field_dictionary
            engine = field._engine()
            if field_dictionary(engine, field._name) is not None:
                return  # Field already exists
        except (KeyError, AttributeError):
            pass  # Field doesn't exist, will create it below

        # The field hasn't been created yet - use _create_field_on_page
        # Store the field in _fields so _create_field_on_page can access it
        if field._name not in self._fields:
            self._fields[field._name] = field

        # Create the field in the engine
        field._create_field_on_page(self, field._name, field._pending_rect, page_index or 0, field._value, field._field_type)

        # Apply pending default_appearance if set
        if hasattr(field, "_pending_default_appearance") and field._pending_default_appearance is not None:
            engine.set_field_appearance(
                field._name,
                font_name=field._pending_default_appearance.font_name,
                font_size=field._pending_default_appearance.font_size,
                text_color=field._pending_default_appearance.text_color,
            )
            field._pending_default_appearance = None

        # Reload fields to update the form
        self._load_fields()

    @property
    def calculation_order(self) -> list[str]:
        """The viewer's calculation sequence as fully qualified field names.

        Reading returns a detached list in stored order. Assign an iterable
        of existing terminal field names to replace it; repeated names retain
        their positions. ``None`` or an empty iterable removes the sequence.
        Names, references and resource limits are checked before editing.

        This configures AcroForm ``/CO`` without running JavaScript, changing
        values or regenerating appearances. Calculation actions are assigned
        separately through ``field.actions["calculate"]``. Reading and writing
        do not decode page content, appearances or scripts.
        """
        from aspose_pdf.engine.form_calculation_order import get_order

        self._document._ensure_not_disposed()
        return get_order(self._document)

    @calculation_order.setter
    def calculation_order(self, values: Iterable[str] | None) -> None:
        from aspose_pdf.engine.form_calculation_order import set_order

        self._document._ensure_not_disposed()
        set_order(self._document, values)

    def _page_index(self, page: Any) -> int:
        if isinstance(page, bool):
            raise TypeError("page must be a Page or a one-based page number")
        if isinstance(page, int):
            return page_index(page, self._document.page_count)
        from aspose_pdf.pages import Page

        if not isinstance(page, Page):
            raise TypeError("page must be a Page or a one-based page number")
        if page._document is not self._document:
            raise PdfValidationException("Page belongs to a different document")
        return page._index

    @staticmethod
    def _alignment_value(alignment: str | int) -> int:
        from aspose_pdf.engine.form_fields import alignment_value

        return alignment_value(alignment)

    @staticmethod
    def _default_appearance(font_size: float, text_color: Any = None) -> str:
        """The ``/DA`` string: the font, its size, and the colour of the value.

        A size of 0 is auto-size (12.7.3.3), which the appearance generator
        resolves against the widget's height.
        """
        if isinstance(font_size, bool) or not isinstance(font_size, (int, float)):
            raise TypeError("font_size must be a number")
        size = float(font_size)
        if not math.isfinite(size) or size < 0:
            raise PdfValidationException("font_size must be finite and non-negative")
        if text_color is None:
            colour = "0 g"
        else:
            from aspose_pdf.engine.content_authoring import color_operator

            colour = color_operator(text_color, stroking=False)
        return f"/Helv {size:g} Tf {colour}"

    @staticmethod
    def _appearance_options(options: dict[str, Any]) -> dict[str, Any]:
        """The ``/MK`` and ``/BS`` options a factory passes to the engine."""
        allowed = {
            "border_color": "border_color",
            "background_color": "background",
            "border_width": "border_width",
            "border_style": "border_style",
            "rotation": "rotation",
        }
        unknown = set(options) - set(allowed)
        if unknown:
            raise TypeError(
                "Unknown appearance options: " + ", ".join(sorted(unknown))
            )
        return {allowed[key]: value for key, value in options.items()}

    @staticmethod
    def _common_flags(*, read_only: bool, required: bool) -> int:
        if not isinstance(read_only, bool) or not isinstance(required, bool):
            raise TypeError("read_only and required must be booleans")
        return (1 if read_only else 0) | (2 if required else 0)

    def _create_field(self, name: str, field_type: str, widgets, **kwargs) -> Field:
        self._document._ensure_not_disposed()
        self._document._engine_pdf.create_form_field(
            name, field_type, widgets, **kwargs
        )
        self._load_fields()
        field_class = self._field_class(field_type)
        field = self._fields[name]
        # If the field was created as a Field but should be a subclass,
        # replace it with the correct type
        if type(field) is not field_class:
            # Copy the field's attributes to the correct subclass
            new_field = field_class(self, field._name, field._value, field_type=field_type)
            new_field._removed = field._removed
            self._fields[name] = new_field
            field = new_field
        return field

    def add_text_field(
        self,
        name: str,
        page: Any = None,
        rect: Sequence[float] | None = None,
        *,
        widgets: Iterable[tuple[Any, Sequence[float]]] | None = None,
        value: str = "",
        font_size: float = 12,
        font: Any = None,
        multiline: bool = False,
        alignment: str | int = "left",
        read_only: bool = False,
        required: bool = False,
        text_color: Any = None,
        **appearance: Any,
    ) -> Field:
        """Add an editable text field and return it.

        Supply *page* and *rect* for one occurrence, or *widgets* as a nonempty
        iterable of ``(page, rect)`` pairs to repeat the same field. Each page
        is a :class:`~aspose_pdf.pages.Page` from this document or a one-based
        page number; rectangles use unrotated PDF coordinates. Several widgets
        may share a page. All occurrences share one value and configuration,
        with an appearance generated for each rectangle. ``page`` and ``rect``
        cannot be combined with ``widgets``. Placements are checked before the
        field is created, and their count obeys ``max_container_items``.

        *font* embeds a Type0 (CID) field font — bytes/path/``FontDescriptor`` —
        so a non-Latin *value* renders (its ``/AP`` is baked with CID codes at
        authoring time). Without *font*, the Standard-14 ``/DR`` Helvetica is used.

        ``font_size=0`` is **auto-size** (12.7.3.3): the appearance generator
        picks a size that fits the widget. ``text_color`` is the colour the value
        is drawn in, and ``**appearance`` takes ``border_color``,
        ``background_color``, ``border_width``, ``border_style`` and ``rotation``
        — the ``/MK`` and ``/BS`` entries :meth:`Field.set_appearance` also sets.
        """
        if not isinstance(value, str):
            raise TypeError("Text field value must be a string")
        if not isinstance(multiline, bool):
            raise TypeError("multiline must be a boolean")
        flags = self._common_flags(read_only=read_only, required=required)
        if multiline:
            flags |= 1 << 12
        return self._create_field(
            name,
            "text",
            self._text_field_widgets(page, rect, widgets),
            value=value,
            flags=flags,
            default_appearance=self._default_appearance(font_size, text_color),
            alignment=self._alignment_value(alignment),
            font=font,
            **self._appearance_options(appearance),
        )

    def _text_field_widgets(
        self,
        page: Any,
        rect: Sequence[float] | None,
        widgets: Iterable[tuple[Any, Sequence[float]]] | None,
    ) -> list[dict[str, Any]]:
        """Snapshot public placements before the engine validates their geometry."""
        from aspose_pdf.load_limits import _LoadBudget

        self._document._ensure_not_disposed()
        if widgets is None:
            if page is None or rect is None:
                raise TypeError("Provide page and rect, or widgets")
            return [{"page_index": self._page_index(page), "rect": rect}]
        if page is not None or rect is not None:
            raise TypeError("widgets cannot be combined with page or rect")
        if isinstance(widgets, (str, bytes, bytearray, Mapping)) or not isinstance(
            widgets, Iterable
        ):
            raise TypeError("widgets must be an iterable of (page, rect) pairs")
        budget = _LoadBudget(self._document.load_limits)
        result = []
        for index, widget in enumerate(widgets, 1):
            budget.check(index, "max_container_items", "text field widgets")
            if not isinstance(widget, (list, tuple)) or len(widget) != 2:
                raise TypeError("Each widget must be a (page, rect) pair")
            widget_page, widget_rect = widget
            result.append(
                {
                    "page_index": self._page_index(widget_page),
                    "rect": (
                        tuple(widget_rect)
                        if isinstance(widget_rect, (list, tuple))
                        else widget_rect
                    ),
                }
            )
        if not result:
            raise PdfValidationException("widgets must contain at least one placement")
        return result

    def add_checkbox(
        self,
        name: str,
        page: Any,
        rect: Sequence[float],
        *,
        checked: bool = False,
        on_value: str = "Yes",
        read_only: bool = False,
        required: bool = False,
        **appearance: Any,
    ) -> Field:
        """Add a check box with generated Off/on appearances."""
        if not isinstance(checked, bool):
            raise TypeError("checked must be a boolean")
        return self._create_field(
            name,
            "checkbox",
            [{"page_index": self._page_index(page), "rect": rect}],
            value=checked,
            flags=self._common_flags(read_only=read_only, required=required),
            on_value=on_value,
            **self._appearance_options(appearance),
        )

    def add_radio_group(
        self,
        name: str,
        page: Any,
        options: Mapping[str, Sequence[float]]
        | Sequence[tuple[str, Sequence[float]]],
        *,
        value: str | None = None,
        read_only: bool = False,
        required: bool = False,
        **appearance: Any,
    ) -> Field:
        """Add a radio field whose option names map to widget rectangles."""
        items = list(options.items()) if isinstance(options, Mapping) else list(options)
        if not items:
            raise PdfValidationException("Radio group requires at least one option")
        page_index = self._page_index(page)
        widgets = []
        for item in items:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise PdfValidationException(
                    "Radio options must be (value, rectangle) pairs"
                )
            export_value, option_rect = item
            if not isinstance(export_value, str):
                raise TypeError("Radio option values must be strings")
            widgets.append(
                {
                    "page_index": page_index,
                    "rect": option_rect,
                    "export_value": export_value,
                }
            )
        if value is not None and not isinstance(value, str):
            raise TypeError("Radio value must be a string or None")
        flags = self._common_flags(read_only=read_only, required=required) | (1 << 15)
        return self._create_field(
            name,
            "radio",
            widgets,
            value=value,
            flags=flags,
            **self._appearance_options(appearance),
        )

    @staticmethod
    def _choice_exports(options: Sequence[Any]) -> list[str]:
        exports: list[str] = []
        for option in options:
            if isinstance(option, str):
                exports.append(option)
            elif (
                isinstance(option, (list, tuple))
                and len(option) == 2
                and all(isinstance(item, str) for item in option)
            ):
                exports.append(option[0])
            else:
                raise PdfValidationException(
                    "Choice options must be strings or (export, display) pairs"
                )
        if not exports:
            raise PdfValidationException("Choice field requires at least one option")
        if len(set(exports)) != len(exports):
            raise PdfValidationException("Choice option export values must be unique")
        return exports

    def add_list_box(
        self,
        name: str,
        page: Any,
        rect: Sequence[float],
        options: Sequence[str | tuple[str, str]],
        *,
        value: str | Sequence[str] | None = None,
        multiselect: bool = False,
        top_index: int = 0,
        font_size: float = 12,
        alignment: str | int = "left",
        read_only: bool = False,
        required: bool = False,
        text_color: Any = None,
        **appearance: Any,
    ) -> Field:
        """Add a list box with choices and a zero-based first visible option."""
        if isinstance(options, (str, bytes)):
            raise TypeError("options must be a sequence of choices")
        normalized_options = list(options)
        exports = self._choice_exports(normalized_options)
        top_index = validate_top_index(top_index, len(exports))
        if not isinstance(multiselect, bool):
            raise TypeError("multiselect must be a boolean")
        selected = validate_choice_value(value, exports, multiselect=multiselect)
        flags = self._common_flags(read_only=read_only, required=required)
        if multiselect:
            flags |= 1 << 21
        return self._create_field(
            name,
            "listbox",
            [{"page_index": self._page_index(page), "rect": rect}],
            value=selected,
            flags=flags,
            options=normalized_options,
            top_index=top_index,
            default_appearance=self._default_appearance(font_size, text_color),
            alignment=self._alignment_value(alignment),
            **self._appearance_options(appearance),
        )

    def add_combo_box(
        self,
        name: str,
        page: Any,
        rect: Sequence[float],
        options: Sequence[str | tuple[str, str]],
        *,
        value: str | None = None,
        editable: bool = False,
        font_size: float = 12,
        alignment: str | int = "left",
        read_only: bool = False,
        required: bool = False,
        text_color: Any = None,
        **appearance: Any,
    ) -> Field:
        """Add a combo box, optionally allowing values outside its option list."""
        if isinstance(options, (str, bytes)):
            raise TypeError("options must be a sequence of choices")
        normalized_options = list(options)
        exports = self._choice_exports(normalized_options)
        if not isinstance(editable, bool):
            raise TypeError("editable must be a boolean")
        value = validate_choice_value(value, exports, combo=True, editable=editable)
        flags = self._common_flags(read_only=read_only, required=required) | (1 << 17)
        if editable:
            flags |= 1 << 18
        return self._create_field(
            name,
            "combobox",
            [{"page_index": self._page_index(page), "rect": rect}],
            value=value,
            flags=flags,
            options=normalized_options,
            default_appearance=self._default_appearance(font_size, text_color),
            alignment=self._alignment_value(alignment),
            **self._appearance_options(appearance),
        )

    def add_push_button(
        self,
        name: str,
        page: Any,
        rect: Sequence[float],
        *,
        caption: str = "",
        action: Any = None,
        icon: bytes | None = None,
        border_color: Any = None,
        background: Any = None,
        read_only: bool = False,
        required: bool = False,
        **appearance: Any,
    ) -> Field:
        """Add a push button with generated caption/rollover/down appearances.

        *action* is an :class:`~aspose_pdf.interactive.Action` (or a
        ``Destination``, treated as a go-to) run when the button is pressed.
        *border_color* and *background* are DeviceRGB/Gray/CMYK component lists
        for the widget ``/MK`` border and background; the rollover and down
        faces are shaded variants of the background.

        *icon* is raw image bytes (JPEG or non-interlaced 8-bit PNG) used as the
        button's ``/MK /I`` icon. It is wrapped in a form XObject, scaled
        proportionally to fit and centred; with a *caption* the icon takes the
        upper band and the caption sits below it (``/MK /TP 2``), otherwise the
        icon fills the face alone (``/TP 1``).
        """
        if not isinstance(caption, str):
            raise TypeError("caption must be a string")
        flags = self._common_flags(read_only=read_only, required=required) | (1 << 16)
        return self._create_field(
            name,
            "pushbutton",
            [{"page_index": self._page_index(page), "rect": rect}],
            flags=flags,
            caption=caption,
            action=action,
            icon=icon,
            border_color=border_color,
            background=background,
            **self._appearance_options(appearance),
        )

    def add_signature_field(
        self,
        name: str,
        page: Any,
        rect: Sequence[float],
        *,
        read_only: bool = False,
        required: bool = False,
        seed_value: Mapping[str, Any] | None = None,
        lock: Mapping[str, Any] | None = None,
        **appearance: Any,
    ) -> Field:
        """Add an empty (unsigned) signature field and return it.

        Creates an ``/FT /Sig`` field with a widget on *page* and sets the
        AcroForm ``/SigFlags`` ``SignaturesExist`` bit. The field carries no
        value until it is signed, and renders until then as an empty box. Fill
        it with :meth:`aspose_pdf.Document.sign`, whose ``appearance=`` draws
        into that box -- who signed, when, why, and an image if you have one.

        *seed_value* constrains how the field may be signed (``/SV``) — keys
        ``filter``, ``sub_filter``, ``digest_method``, ``reasons``, plus
        ``required`` naming those a signer must honour rather than prefer.
        *lock* (``/Lock``) names the fields this signature freezes: ``action``
        of ``All``/``Include``/``Exclude`` and, for the latter two, ``fields``.
        """
        return self._create_field(
            name,
            "signature",
            [{"page_index": self._page_index(page), "rect": rect}],
            flags=self._common_flags(read_only=read_only, required=required),
            seed_value=seed_value,
            field_lock=lock,
            **self._appearance_options(appearance),
        )

    # --- form data in and out: dictionaries, CSV, JSON, FDF and XFDF -------------------

    def to_dict(self) -> dict[str, Any]:
        """Return a snapshot of field values keyed by fully qualified names.

        Checkboxes are booleans, radio buttons are state names or ``None``,
        and multiselect list boxes always contain lists, even with zero or one
        selection. Other values are strings or ``None``. Signature fields and
        push buttons are omitted. Read-only and no-export fields are included;
        this is data exchange, not a viewer's form submission.
        """
        self._document._ensure_not_disposed()
        self._load_fields()
        values: dict[str, Any] = {}
        for field in self._fields.values():
            if field.field_type in ("signature", "pushbutton"):
                continue
            value = field.value
            if field.multi_select:
                if isinstance(value, list):
                    value = list(value)
                else:
                    value = [] if value is None else [value]
            elif isinstance(value, list):
                value = list(value)
            values[field.name] = value
        return values

    def fill(self, values: Mapping[str, Any], *, strict: bool = True) -> list[str]:
        """Fill fields from a flat mapping and return the names updated, in order.

        Values are strings, booleans, ``None``, or lists/tuples of strings.
        They must suit the field's type and choice options. ``None`` clears a
        text field, unchecks a checkbox, or clears a radio/choice selection.
        Names and values are validated before any field is changed. Unknown
        names raise ``KeyError`` unless ``strict=False``; signatures and push
        buttons are always skipped. Each update uses :attr:`Field.value`, with
        its existing appearance-generation capabilities and limitations.
        """
        from aspose_pdf.load_limits import _LoadBudget

        self._document._ensure_not_disposed()
        if not isinstance(values, Mapping):
            raise TypeError("values must be a mapping of field names to values")
        if not isinstance(strict, bool):
            raise TypeError("strict must be a boolean")
        budget = _LoadBudget(self._document.load_limits)
        budget.check(len(values), "max_container_items", "form data fields")
        self._load_fields()
        prepared: list[tuple[Field, Any]] = []
        for index, (name, value) in enumerate(values.items(), 1):
            budget.check(index, "max_container_items", "form data fields")
            if not isinstance(name, str):
                raise TypeError("form data field names must be strings")
            if isinstance(value, (list, tuple)):
                budget.check(len(value), "max_container_items", "form data values")
                if not all(isinstance(item, str) for item in value):
                    raise TypeError("form data lists must contain only strings")
                value = list(value)
            elif value is not None and not isinstance(value, (str, bool)):
                raise TypeError(
                    "form data values must be strings, booleans, lists or None"
                )
            texts = value if isinstance(value, list) else [value]
            try:
                for text in texts:
                    if isinstance(text, str):
                        text.encode("utf-16-be")
            except UnicodeError as exc:
                raise PdfValidationException(
                    f"Field '{name}' contains invalid Unicode text"
                ) from exc
            field = self._fields.get(name)
            if field is None:
                if strict:
                    raise KeyError(f"Field '{name}' not found")
                continue
            if field.field_type in ("signature", "pushbutton"):
                continue
            if field.field_type == "checkbox":
                if value is None:
                    value = False
                if not isinstance(value, bool):
                    raise TypeError(f"Checkbox '{name}' requires a boolean or None")
            elif field.field_type == "radio":
                if value is not None and not isinstance(value, str):
                    raise TypeError(f"Radio field '{name}' requires a string or None")
                if value not in (None, "Off") and value not in field.export_values:
                    raise PdfValidationException(
                        f"Radio field '{name}' value is not one of the options"
                    )
            elif field.field_type in ("listbox", "combobox"):
                value = validate_choice_value(
                    value,
                    [export for export, _display in field.options],
                    combo=field.field_type == "combobox",
                    editable=field.editable,
                    multiselect=field.multi_select,
                )
            else:
                if value is not None and not isinstance(value, str):
                    raise TypeError(f"Text field '{name}' requires a string or None")
                value = "" if value is None else value
            prepared.append((field, value))

        # Build field map once for O(1) field lookups during bulk updates
        engine = self._document._engine_pdf
        field_map = engine._build_field_map()

        try:
            for field, value in prepared:
                field._set_value_with_map(value, field_map)
        finally:
            self._load_fields()
        return [field.name for field, _value in prepared]

    def reset(
        self, fields: Iterable[str] | None = None, *, strict: bool = True
    ) -> list[str]:
        """Restore all fields, or selected fully qualified names, to their defaults.

        Defaults come from ``/DV``, including inherited values. Without a
        default, text is cleared to ``""``, checkboxes are unchecked, and
        radio/choice selections are cleared. Signature fields and push buttons
        are skipped. Read-only and no-export fields can be reset programmatically.

        ``fields=None`` resets all data fields in form order. An iterable of
        names resets each distinct name once, in input order; an empty iterable
        does nothing. Unknown names raise ``KeyError`` unless ``strict=False``.
        A bare string is refused. All names and default values are validated
        before any update. Returns the names reset and uses :meth:`fill`'s
        existing value/appearance path, with the same font limitations.
        """
        from aspose_pdf.engine.cos import PdfArray, PdfName, PdfNull, PdfString
        from aspose_pdf.engine.form_fields import text_of
        from aspose_pdf.load_limits import _LoadBudget

        self._document._ensure_not_disposed()
        if not isinstance(strict, bool):
            raise TypeError("strict must be a boolean")
        if fields is not None and (
            isinstance(fields, (str, bytes, bytearray))
            or not isinstance(fields, Iterable)
        ):
            raise TypeError("fields must be an iterable of field names or None")
        self._load_fields()
        budget = _LoadBudget(self._document.load_limits)
        selected: dict[str, Field] = {}
        for index, name in enumerate(self._fields if fields is None else fields, 1):
            budget.check(index, "max_container_items", "form reset field names")
            if not isinstance(name, str):
                raise TypeError("form reset field names must be strings")
            field = self._fields.get(name)
            if field is None:
                if strict:
                    raise KeyError(f"Field '{name}' not found")
                continue
            if field.field_type not in ("signature", "pushbutton"):
                selected[name] = field

        values: dict[str, Any] = {}
        engine = self._document._engine_pdf
        for name, field in selected.items():
            default = field._attribute("DV")
            if default is None or isinstance(default, PdfNull):
                value = field.default_value
            else:
                allowed = isinstance(default, (PdfString, PdfName))
                if isinstance(default, PdfArray):
                    budget.check(
                        len(default.items), "max_container_items", "form reset default values"
                    )
                    allowed = field.field_type == "listbox" and field.multi_select
                    allowed = allowed and all(
                        isinstance(engine._resolve(item), (PdfString, PdfName))
                        for item in default.items
                    )
                if not allowed:
                    raise PdfValidationException(
                        f"Field '{name}' has an invalid default value"
                    )
                if field.field_type in ("checkbox", "radio"):
                    state = text_of(engine, default)
                    if state != "Off" and state not in field.export_values:
                        raise PdfValidationException(
                            f"Field '{name}' default is not one of its button states"
                        )
                value = field.default_value
            if field.multi_select:
                if isinstance(value, list):
                    value = list(value)
                else:
                    value = [] if value is None else [value]
            values[name] = value
        return self.fill(values)

    def to_schema(self) -> dict[str, Any]:
        """Return a detached, versioned description of this AcroForm template.

        Schema version 1 contains ``schema_version`` and a ``fields`` array in
        form order, including signature fields and push buttons. Every entry
        reports fully qualified and partial names, alternate/mapping names,
        field type, flags, read-only/required/no-export status, typed defaults,
        text length/multiline/password/comb settings, choice export/display
        pairs, button on-state values, multiselect and editable-combo flags.

        Inheritable rules come from the nearest ancestor. Current answers,
        signature contents, actions and appearance streams are not exported.
        Text defaults are strings or None; checkboxes are booleans, radio and
        single-choice defaults are strings or None, multiselect defaults are
        always lists. Signature/button defaults are None. Returned dictionaries
        and lists are independent of the document and later schema calls.

        This is a metadata inventory, not a JSON Schema standard document or
        complete business-rule validation. It does not run JavaScript, process
        XFA, verify signatures or decode page/image/appearance streams. Parser
        and resource-limit errors and malformed supported metadata propagate.
        """
        from aspose_pdf.engine.form_schema import schema

        self._document._ensure_not_disposed()
        return schema(self._document._engine_pdf)

    def to_json_schema(self) -> dict[str, Any]:
        """Describe normalized flat form answers with JSON Schema Draft 2020-12.

        Property names are fully qualified field names, including literal dots,
        following :meth:`to_dict`. Signature fields and push buttons are omitted;
        read-only and no-export data fields are included. Unknown properties are
        rejected. Required fields must be present and answered: text must contain
        a non-whitespace character, checkboxes must be true, and multiselects
        must contain at least one distinct allowed export value. A declared
        empty-string choice is a valid selection, including in editable combos.

        Text maximum lengths and choice/on-state restrictions use inherited
        metadata. Optional text and single choices accept None; checkboxes use
        booleans and multiselects use arrays, matching normalized snapshots.
        Choice lists use export values, not display labels. Missing readable
        radio states impose no enum restriction. Editable combos accept custom
        text. Filling aliases and malformed raw COS values are not modeled.

        Field labels become titles, read-only flags become readOnly annotations,
        and template defaults become default annotations, even if an existing
        default fails the constraints. These annotations neither fill nor enforce
        immutability. Current answers, actions and appearance contents are not
        read or exported. The result is detached, bounded by the metadata reader's
        resource limits, and does not modify the PDF or decode page streams.

        This describes local value rules, not JavaScript, XFA or business logic.
        No validator or network access is required to generate the schema.
        """
        from aspose_pdf.engine.form_json_schema import to_json_schema

        return to_json_schema(self.to_schema())

    def export_json_schema(
        self, destination: Any = None, *, overwrite: bool = True,
    ) -> bytes:
        """Return UTF-8 JSON Schema, optionally writing a path or binary stream.

        Uses :meth:`to_json_schema`. Reading and bounded encoding finish before
        output is touched. Files are written atomically, creating parent folders;
        overwrite=False refuses existing files. Streams support short writes,
        are written at their current position and remain open.
        """
        from pathlib import Path

        from aspose_pdf._export_files import write_files
        from aspose_pdf.engine.form_schema import to_json
        from aspose_pdf.engine.stream_output import write_all
        from aspose_pdf.load_limits import _LoadBudget

        self._document._ensure_not_disposed()
        if not isinstance(overwrite, bool):
            raise PdfValidationException("overwrite must be a boolean")
        data = to_json(self.to_json_schema(), _LoadBudget(self._document.load_limits))
        if destination is not None:
            if hasattr(destination, "write"):
                write_all(destination, data)
            else:
                write_files([(Path(destination), data)], overwrite)
        return data

    def export_schema(self, destination: Any = None, *, overwrite: bool = True) -> bytes:
        """Return UTF-8 schema JSON, optionally writing a path or binary stream.

        The schema is :meth:`to_schema`'s metadata inventory, with version 1.
        Encoding finishes before any destination is touched. Paths are written
        atomically, creating parent folders; ``overwrite=False`` refuses an
        existing file. Streams are written from their current position with
        short-write handling and left open. The returned bytes match the output.
        """
        from pathlib import Path

        from aspose_pdf._export_files import write_files
        from aspose_pdf.engine.form_schema import to_json
        from aspose_pdf.engine.stream_output import write_all
        from aspose_pdf.load_limits import _LoadBudget

        self._document._ensure_not_disposed()
        if not isinstance(overwrite, bool):
            raise PdfValidationException("overwrite must be a boolean")
        data = to_json(self.to_schema(), _LoadBudget(self._document.load_limits))
        if destination is not None:
            if hasattr(destination, "write"):
                write_all(destination, data)
            else:
                write_files([(Path(destination), data)], overwrite)
        return data

    def export_csv(
        self,
        destination: Any = None,
        *,
        fields: Iterable[str] | None = None,
        delimiter: str = ",",
        encoding: str = "utf-8",
        overwrite: bool = True,
    ) -> bytes:
        """Return CSV bytes with field-name headers and one row of current answers.

        ``fields=None`` exports data fields in form order, matching
        :meth:`to_dict`: read-only and no-export fields are included, and
        signatures and push buttons are omitted. An iterable of fully qualified
        names selects and orders columns; unknown names raise ``KeyError`` and
        duplicates are refused. An empty selection or form returns ``b""``.

        Text, radio and single-choice values keep their stored spelling;
        ``None`` becomes an empty cell, checkboxes use ``true``/``false``, and
        multiselect values become compact JSON arrays inside a cell, including
        ``[]`` for no selection. Standard CSV quoting preserves delimiters,
        double quotes and embedded newlines. Records use CRLF. ``delimiter``
        is one character; ``encoding="utf-8-sig"`` adds a spreadsheet BOM.
        CSV does not retain PDF field types or distinguish None from empty text.

        Encoding completes before writing a path or binary stream. Paths are
        replaced atomically, creating parent folders; ``overwrite=False``
        refuses existing paths. Streams receive bytes at their current position,
        retry short writes and remain open. Text and output sizes obey the
        document's resource limits. No form data or page content is modified.
        """
        from pathlib import Path

        from aspose_pdf._export_files import write_files
        from aspose_pdf.engine.form_csv_export import to_csv
        from aspose_pdf.engine.stream_output import write_all
        from aspose_pdf.load_limits import _LoadBudget

        self._document._ensure_not_disposed()
        if not isinstance(overwrite, bool):
            raise PdfValidationException("overwrite must be a boolean")
        data = to_csv(
            self.to_dict(),
            fields=fields,
            delimiter=delimiter,
            encoding=encoding,
            budget=_LoadBudget(self._document.load_limits),
        )
        if destination is not None:
            if hasattr(destination, "write"):
                write_all(destination, data)
            else:
                write_files([(Path(destination), data)], overwrite)
        return data

    def export_json(self, destination: Any = None) -> bytes:
        """Return UTF-8 JSON form data, optionally writing a path or binary stream.

        The JSON object has the same flat schema as :meth:`to_dict`. Files are
        replaced atomically, and short stream writes are retried.
        """
        from aspose_pdf.engine.form_json import to_json

        return self._export(lambda _engine: to_json(self.to_dict()), destination)

    def import_json(self, source: Any, *, strict: bool = True) -> list[str]:
        """Fill from UTF-8 JSON in a path, bytes, or readable binary stream.

        See :meth:`fill` for values and unknown-field handling. Duplicate keys,
        non-finite numbers and malformed data are rejected. Input size,
        nesting and container sizes obey ``document.load_limits``.
        """
        from aspose_pdf.engine.form_json import read_json

        data, budget = self._read_data(source)
        return self.fill(read_json(data, budget), strict=strict)

    def export_fdf(self, destination: Any = None) -> bytes:
        """The form's data as FDF (ISO 32000-1 12.7.8), written to *destination* if given.

        Every field is listed by its partial name under its parents, with the
        value the document stores for it -- on a parent, where a parent holds
        it. A signature's value is not form data and is left out. *destination*
        is a path (replaced in one step) or a writable binary stream.
        """
        from aspose_pdf.engine.form_data import to_fdf

        return self._export(to_fdf, destination)

    def export_xfdf(self, destination: Any = None) -> bytes:
        """The form's data as XFDF (ISO 19444-1), written to *destination* if given.

        See :meth:`export_fdf`.
        """
        from aspose_pdf.engine.form_data import to_xfdf

        return self._export(to_xfdf, destination)

    def export_xml(self, destination: Any = None) -> bytes:
        """The form's data as XML, written to *destination* if given.

        Every field is listed by its partial name under its parents, with the
        value the document stores for it. A signature's value is not form data
        and is left out. Button field values are also not exported.
        *destination* is a path (replaced in one step) or a writable binary stream.

        See :meth:`export_fdf`.
        """
        from aspose_pdf.engine.form_data import _to_xml

        return self._export(_to_xml, destination)

    def import_fdf(self, source: Any) -> list[str]:
        """Fill the form from FDF data and return the names of the fields it named.

        Each value is set as :attr:`Field.value` sets it, redrawing the field;
        a value on a parent field is the value of its kids that have none of
        their own. ``/Ff``, ``/SetFf`` and ``/ClrFf`` change the field's flags
        and ``/F``, ``/SetF`` and ``/ClrF`` its widgets'. Fields the document
        does not have are skipped, and a signature field's value is never
        imported. *source* is a path, bytes or a readable binary stream.
        """
        from aspose_pdf.engine.form_data import read_fdf

        return self._import(read_fdf, source)

    def import_xfdf(self, source: Any) -> list[str]:
        """Fill the form from XFDF data; see :meth:`import_fdf`.

        A file with a DOCTYPE or entity declarations is refused: XFDF needs
        neither, and they are how XML is made to expand without bound.
        """
        from aspose_pdf.engine.form_data import read_xfdf

        return self._import(read_xfdf, source)

    def _export(self, writer: Any, destination: Any) -> bytes:
        from aspose_pdf.engine.file_output import write_file_atomically
        from aspose_pdf.engine.stream_output import write_all

        self._document._ensure_not_disposed()
        data = writer(self._document._engine_pdf)
        if destination is None:
            return data
        if hasattr(destination, "write"):
            write_all(destination, data)
        else:
            write_file_atomically(destination, data)
        return data

    def _import(self, reader: Any, source: Any) -> list[str]:
        from aspose_pdf.engine.form_data import apply

        data, budget = self._read_data(source)
        imported = apply(self._document._engine_pdf, reader(data, budget))
        self._load_fields()
        return imported

    def _read_data(self, source: Any) -> tuple[bytes, _LoadBudget]:
        import os

        from aspose_pdf.load_limits import _LoadBudget, _read_limited

        self._document._ensure_not_disposed()
        budget = _LoadBudget(self._document.load_limits)
        if isinstance(source, (bytes, bytearray)):
            data = bytes(source)
            budget.check_input(len(data))
        elif isinstance(source, (str, os.PathLike)):
            with open(source, "rb") as stream:
                data = _read_limited(stream, budget)
        elif hasattr(source, "read"):
            data = _read_limited(source, budget)
        else:
            raise TypeError("source must be a path, bytes or a readable binary stream")
        return data, budget

    def remove_field(self, name: str) -> Field:
        """Remove a field by fully qualified name and return the removed field."""
        try:
            field = self[name]
        except KeyError:
            raise KeyError(f"Field '{name}' not found") from None
        order = self.calculation_order
        if not self._document._engine_pdf.remove_form_field(name):
            raise KeyError(f"Field '{name}' not found")
        # Mark the field as removed and remove from the dict without a full reload
        field._removed = True
        self._fields.pop(name, None)
        if name in order:
            self.calculation_order = [entry for entry in order if entry != name]
        return field

    def generate_appearances(self, *, keep_existing: bool = False) -> int:
        """Regenerate field appearance streams from the current field values.

        Builds the visible appearance (``/AP``) of text and choice fields from
        their values and default appearance, and updates check box / radio
        ``/AS`` states. Missing caption-only push-button appearances are also
        generated, so the form renders without relying on ``/NeedAppearances``.
        With *keep_existing*, existing normal appearances of text, choice and
        signature widgets are preserved while missing ones are built. Returns
        the number of widgets updated.
        """
        if self._document and self._document._engine_pdf:
            return self._document._engine_pdf.generate_field_appearances(
                keep_existing=keep_existing
            )
        return 0

    def flatten(
        self,
        fields: bool | Iterable[str] = True,
        *,
        annotations: bool = True,
        pages: Iterable[int] | None = None,
        strict: bool = True,
    ) -> None:
        """Bake selected fields, with the filters of :meth:`Document.flatten`.

        The legacy default includes non-widget annotations. Pass
        ``annotations=False`` to bake only fields, optionally selected by fully
        qualified names. ``pages`` uses one-based page numbers. Widgets on other
        pages, Hidden/NoView objects and objects without usable appearances
        remain interactive. On a later page's failure, completed pages remain
        flattened and this instance's field handles are refreshed.
        """
        try:
            self._document.flatten(
                fields=fields, annotations=annotations, pages=pages, strict=strict
            )
        finally:
            # Independently constructed Form instances have their own handles.
            if self is not self._document._form:
                self._load_fields()


    def validate(
        self,
        fields: Iterable[str] | None = None,
        *,
        strict: bool = True,
    ) -> list[FormValidationIssue]:
        """Check stored field values without modifying the PDF.

        Return at most one immutable issue per terminal data field, in form
        order, or in the order of distinct fully qualified names in ``fields``.
        Unknown names raise ``KeyError`` unless ``strict=False``. Signature
        fields and push buttons are skipped; read-only/no-export fields are not.

        Codes are ``invalid_value``, ``required``, ``max_length`` and
        ``invalid_choice``, in that precedence. Text length counts Unicode code
        points, including whitespace. Defaults do not stand in for current
        values. The check neither runs JavaScript nor verifies signatures,
        appearances, or PDF conformance. Parser and resource errors propagate.
        """
        from aspose_pdf.engine.form_validation import validate_form_fields

        self._document._ensure_not_disposed()
        return validate_form_fields(self._document._engine_pdf, fields, strict=strict)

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
        PdfValidationException
            If the field name is invalid or the value is not valid for the field type.
        KeyError
            If the field does not exist.

        Examples
        --------
        Fill text fields::

            form = document.form
            form.fill_field("name", "John Doe")
            form.fill_field("address", "123 Main St")

        Fill checkbox::

            form.fill_field("subscribe", "Yes")

        Fill radio button by index::

            form.fill_field("gender", 0)  # Select first option

        Fill list box::

            form.fill_field("colors", "Red")
        """
        self._document._ensure_not_disposed()

        if not isinstance(field_name, str):
            raise TypeError(f"field_name must be a string, got {type(field_name).__name__}")

        if field_name not in self._fields:
            raise KeyError(f"Field '{field_name}' not found")

        # Use the engine's set_field_value method to fill the field
        self._document._engine_pdf.set_field_value(field_name, field_value)

        # Reload fields to update the field value
        self._load_fields()
        return True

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
        PdfValidationException
            If a field name is invalid or a value is not valid for the field type.
        KeyError
            If a field does not exist.
        TypeError
            If field_names or field_values is not a sequence.
        ValueError
            If field_names and field_values have different lengths.

        Examples
        --------
        Fill multiple text fields::

            form = document.form
            form.fill_fields(["name", "address"], ["John Doe", "123 Main St"])

        Fill checkbox and text field::

            form.fill_fields(["name", "subscribe"], ["John Doe", True])
        """
        self._document._ensure_not_disposed()

        if not isinstance(field_names, (list, tuple)):
            raise TypeError(f"field_names must be a sequence, got {type(field_names).__name__}")

        if not isinstance(field_values, (list, tuple)):
            raise TypeError(f"field_values must be a sequence, got {type(field_values).__name__}")

        if len(field_names) != len(field_values):
            raise ValueError(f"field_names and field_values must have the same length, got {len(field_names)} and {len(field_values)}")

        # Build field map for efficient lookups
        field_map = self._document._engine_pdf._build_field_map()

        # Fill each field using the field map
        for name, value in zip(field_names, field_values):
            self._document._engine_pdf.set_field_value(name, value, field_map)

        # Reload fields to update all field values
        self._load_fields()
        return True


class UnsignedContent:
    """Represents a collection of unsigned content elements in a PDF document.

    Based on net.aspose.pdf.security.unsignedcontentabsorber.unsignedcontentabsorber.unsignedcontent.
    """

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = ("_extra", "annotations", "form_fields", "pages")


    def __init__(
        self,
        pages: list[Any] | None = None,
        form_fields: list[Any] | None = None,
        annotations: list[Any] | None = None,
        **kwargs: Any,
    ) -> None:
        self.pages: list[Any] = pages or []
        self.form_fields: list[Any] = form_fields or []
        self.annotations: list[Any] = annotations or []
        self._extra: dict[str, Any] = kwargs

    def add_page(self, page: Any) -> None:
        """Add a page to the unsigned content."""
        self.pages.append(page)

    def remove_page(self, page: Any) -> None:
        """Remove a page from the unsigned content if present."""
        if page in self.pages:
            self.pages.remove(page)

    def add_form_field(self, field: Any) -> None:
        """Add a form field to the unsigned content."""
        self.form_fields.append(field)

    def remove_form_field(self, field: Any) -> None:
        """Remove a form field from the unsigned content if present."""
        if field in self.form_fields:
            self.form_fields.remove(field)

    def add_annotation(self, annotation: Any) -> None:
        """Add an annotation to the unsigned content."""
        self.annotations.append(annotation)

    def remove_annotation(self, annotation: Any) -> None:
        """Remove an annotation from the unsigned content if present."""
        if annotation in self.annotations:
            self.annotations.remove(annotation)

    def reset(self) -> None:
        """Reset all collections to empty lists."""
        self.pages.clear()
        self.form_fields.clear()
        self.annotations.clear()
        self._extra.clear()

    def clear(self, category: str) -> None:
        """Remove all items from the specified category.

        Args:
            category: Must be one of 'pages', 'form_fields', or 'annotations'.

        Raises:
            ValueError: If category is not one of the allowed values.
        """
        if category == "pages":
            self.pages.clear()
        elif category == "form_fields":
            self.form_fields.clear()
        elif category == "annotations":
            self.annotations.clear()
        else:
            raise ValueError("category must be one of 'pages', 'form_fields', or 'annotations'")

    def __repr__(self) -> str:
        return (
            f"UnsignedContent(pages={len(self.pages)}, "
            f"form_fields={len(self.form_fields)}, "
            f"annotations={len(self.annotations)})"
        )


class UnsignedContentAbsorber:
    """Extract the pages, form fields and annotations no signature covers.

    For a :class:`~aspose_pdf.document.Document`, content is *unsigned* when it
    is new or different since the newest signature that verifies: added or
    changed by a later incremental update, or edited in memory. A page counts
    when it, its content streams or the resources it draws with changed; an
    annotation when it or its appearance did; a field when it or its widgets
    did. A document that carries no valid signature is unsigned throughout.

    Any other object is read by duck typing: it exposes ``form_fields`` and
    ``annotations`` (or ``form`` and ``pages``), whose items carry an
    ``is_signed`` or ``signed`` flag; an item with neither is unsigned.
    """

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = ("_document", "_extracted")


    def __init__(self, document: Document):
        self._document = document
        self._extracted: UnsignedContent | None = None

    def reset(self) -> None:
        """Clear the last extracted content."""
        self._extracted = None

    def get_extracted(self) -> UnsignedContent | None:
        """Return the last extracted content, if any."""
        return self._extracted

    def has_extracted(self) -> bool:
        """True if extraction has been performed."""
        return self._extracted is not None

    @staticmethod
    def _extract_from_document(doc: Any, engine: Any) -> UnsignedContent:
        """What a real document's signatures leave uncovered.

        Reading ``is_signed`` flags that pages, fields and annotations do not
        have reported everything in a signed document as unsigned -- the
        signature field included.
        """
        from .engine.signed_changes import changes_since_signing

        changes = changes_since_signing(engine)
        pages = list(doc.pages)
        fields = list(doc.form.fields)
        annotations = [
            (page_index, annot_index, annotation)
            for page_index, page in enumerate(pages)
            for annot_index, annotation in enumerate(page.annotations)
        ]
        if changes is None:
            return UnsignedContent(
                pages=pages,
                form_fields=fields,
                annotations=[annotation for _, _, annotation in annotations],
            )
        return UnsignedContent(
            pages=[page for index, page in enumerate(pages) if changes.page_changed(index)],
            form_fields=[field for field in fields if changes.field_changed(field.name)],
            annotations=[
                annotation
                for page_index, annot_index, annotation in annotations
                if changes.annotation_changed(page_index, annot_index)
            ],
        )

    @staticmethod
    def _is_unsigned(item: Any) -> bool:
        """Return ``True`` if *item* is not signed."""
        if hasattr(item, "is_signed"):
            return not bool(getattr(item, "is_signed"))
        if hasattr(item, "signed"):
            return not bool(getattr(item, "signed"))
        return True

    @staticmethod
    def _collect_unsigned(items: Iterable[Any]) -> list[Any]:
        """Collect unsigned elements from *items*.

        The function materialises the iterator into a list to provide a stable
        deterministic order, matching the iteration order of the source
        collection.
        """
        return [item for item in items if UnsignedContentAbsorber._is_unsigned(item)]

    def extract(self) -> UnsignedContent:
        """Extract unsigned form fields and annotations from the document.

        Returns
        -------
        UnsignedContent
            An object containing lists of unsigned form fields and annotations.
        """
        doc = self._document
        engine = getattr(doc, "_engine_pdf", None)
        if getattr(engine, "_cos_doc", None) is not None:
            content = self._extract_from_document(doc, engine)
            self._extracted = content
            return content

        # 1. Collect unsigned form fields
        form_fields: Iterable[Any] = []
        if hasattr(doc, "form"):
            form_fields = doc.form
        elif hasattr(doc, "form_fields"):
            form_fields = doc.form_fields

        unsigned_fields = self._collect_unsigned(form_fields)

        # 2. Collect unsigned annotations from all pages
        unsigned_annotations = []
        if hasattr(doc, "pages"):
            for page in doc.pages:
                if hasattr(page, "annotations"):
                    unsigned_annotations.extend(self._collect_unsigned(page.annotations))
        elif hasattr(doc, "annotations"):
            unsigned_annotations = self._collect_unsigned(doc.annotations)

        # 3. Report all pages as unsigned content.
        unsigned_pages = []
        if hasattr(doc, "pages"):
            unsigned_pages = list(doc.pages)

        content = UnsignedContent(
            pages=unsigned_pages,
            form_fields=unsigned_fields,
            annotations=unsigned_annotations,
        )
        self._extracted = content
        return content
