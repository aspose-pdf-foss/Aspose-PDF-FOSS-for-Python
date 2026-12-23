"""Outline (bookmark) support for PDF documents."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from aspose_pdf._page_numbers import page_index as _index


class OutlineItem:
    """A single bookmark entry in a PDF outline tree.

    Attributes
    ----------
    title : str
        Display text of the bookmark.
    page_index : int or None
        Zero-based index of the destination page; ``None`` for a bookmark
        that lands on no page of this document.
    is_bold : bool
        Whether the bookmark title should be rendered in bold.
    is_italic : bool
        Whether the bookmark title should be rendered in italic.
    open : bool
        Whether a viewer shows this bookmark unfolded, with its children
        visible. ``False`` by default, which is how a bookmark tree is written
        unless asked otherwise.
    children : List[OutlineItem]
        Nested child bookmarks.

    .. note::
        The ``_parent`` attribute is an implementation detail and should not
        be accessed directly. It is used internally to track parent-child
        relationships between outline items.
    """

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = (
        "_color",
        "_destination",
        "_loaded_target",
        "_page_index",
        "_parent",
        "children",
        "is_bold",
        "is_italic",
        "open",
        "title",
    )


    def __init__(
        self,
        title: str,
        page_index: int | None = 1,
        *,
        is_bold: bool = False,
        is_italic: bool = False,
        color: Any = None,
        open: bool = False,
        destination: object | None = None,
    ) -> None:
        self.title: str = title
        self.is_bold: bool = is_bold
        self.is_italic: bool = is_italic
        self.open: bool = bool(open)
        self._color: tuple[float, float, float] | None = None
        self.color = color
        # What the item was loaded with, exactly as the file holds it, so a
        # document that is merely opened and saved keeps its bookmarks. The
        # two public ways of naming a target drop it, because the caller has
        # then said where the bookmark goes.
        self._loaded_target: tuple[str, object] | None = None
        self._parent: OutlineItem | None = None
        self._page_index = None if page_index is None else _index(page_index)
        self._destination = destination
        self.children: list[OutlineItem] = []

    @property
    def color(self) -> tuple[float, float, float] | None:
        """The colour a viewer draws the title in (``/C``), or ``None``.

        ISO 32000-1 Table 153 types the entry as three **DeviceRGB** numbers, so
        this is the one colour in the package that is RGB only: a grey or a CMYK
        value has no entry to go in. It is read the way every other colour is --
        three components in 0..1 or 0..255, a ``"#rrggbb"`` string, or a
        :class:`~aspose_pdf.color.Color` -- and ``None`` leaves the entry out,
        which is what makes a viewer use its own colour.
        """
        return self._color

    @color.setter
    def color(self, value: Any) -> None:
        if value is None:
            self._color = None
            return
        from aspose_pdf.engine.content_authoring import normalize_color
        from aspose_pdf.exceptions import PdfValidationException

        components = normalize_color(value)
        if len(components) != 3:
            raise PdfValidationException(
                "A bookmark colour is three DeviceRGB components (Table 153); "
                f"this one has {len(components)}."
            )
        self._color = components

    @property
    def page_index(self) -> int | None:
        """One-based number of the page the bookmark lands on.

        ``None`` when it lands on no page of this document: it has no target,
        its action goes elsewhere (a URI, a script), or it names a destination
        the document does not define. Such a bookmark used to read as page 0,
        and saving wrote a jump to page 1 into one that had no target at all.
        Setting ``None`` makes a bookmark with no target.
        """
        return None if self._page_index is None else self._page_index + 1

    @page_index.setter
    def page_index(self, value: int | None) -> None:
        self._page_index = None if value is None else _index(value)
        self._destination = None
        self._loaded_target = None

    @property
    def destination(self) -> object | None:
        """Typed target: an ``aspose_pdf.interactive`` Destination or Action.

        When set it overrides :attr:`page_index`, which is the fit-to-page
        default. A **string** names a destination the document defines (see
        :attr:`aspose_pdf.Document.destinations`), and is written as the name
        itself so the bookmark follows whatever that name is later pointed at.

        Reading it gives back the target of a bookmark loaded from a file, or
        ``None`` when that target is one this API does not model -- a named
        destination, or an action type it has no class for. Such a target is
        still written back unchanged, and :attr:`page_index` still reports the
        page a defined name lands on; it is only this typed view that is
        unavailable.
        """
        return self._destination

    @destination.setter
    def destination(self, value: object | None) -> None:
        self._destination = value
        self._loaded_target = None

    def add(self, item: OutlineItem) -> OutlineItem:
        """Append *item* as a child of this outline entry and return it."""
        if not isinstance(item, OutlineItem):
            raise TypeError("item must be an OutlineItem")
        self.children.append(item)
        item._parent = self
        return item

    def move_to(self, new_parent: OutlineItem) -> None:
        """Move this outline entry to be a child of *new_parent*.

        Detaches this entry from its current parent (if any) and appends it as
        a child of *new_parent*. If this entry is already a child of
        *new_parent*, the method does nothing. The operation preserves this
        entry's own children, title, destination, and all other attributes.

        Parameters
        ----------
        new_parent : OutlineItem
            The new parent outline entry. Must not be ``None``, must not be
            this entry itself, and must not be an ancestor of this entry.

        Raises
        ------
        TypeError
            If *new_parent* is ``None``.
        ValueError
            If *new_parent* is this entry or an ancestor of this entry.
        """
        if new_parent is None:
            raise TypeError("new_parent must not be None")
        if not isinstance(new_parent, OutlineItem):
            raise TypeError("new_parent must be an OutlineItem")
        if new_parent is self:
            raise ValueError("Cannot move an outline entry to itself")
        # If already a child of new_parent, do nothing (no-op)
        if self._parent is new_parent:
            return
        # Check if new_parent is an ancestor of self (cycle detection)
        ancestor = self._parent
        while ancestor is not None:
            if ancestor is new_parent:
                raise ValueError("Cannot move an outline entry to its own ancestor")
            ancestor = ancestor._parent
        # Check if new_parent is a descendant of self (cycle detection in reverse)
        descendant = new_parent
        while descendant is not None:
            if descendant is self:
                raise ValueError("Cannot move an outline entry to its own descendant")
            descendant = descendant._parent

        # Remove from current parent
        if self._parent is not None:
            self._parent.children.remove(self)
            self._parent = None

        # Add to new parent (which sets _parent)
        new_parent.children.append(self)
        self._parent = new_parent

    def __repr__(self) -> str:
        return (
            f"OutlineItem(title={self.title!r}, page_index={self.page_index}, "
            f"children={len(self.children)})"
        )

    @property
    def destination_name(self) -> str | None:
        """The destination name this bookmark targets, when it targets one."""
        if isinstance(self._destination, str):
            return self._destination
        loaded = self._loaded_target
        if loaded is not None and loaded[0] == "Dest":
            raw = loaded[1]
            value = getattr(raw, "value", None)
            if isinstance(value, bytes):
                return value.decode("latin-1")
            name = getattr(raw, "name", None)
            if isinstance(name, str):
                return name.lstrip("/")
        return None

    def _to_dict(self) -> dict:
        return {
            "title": self.title,
            "page_index": self._page_index,
            "is_bold": self.is_bold,
            "is_italic": self.is_italic,
            "color": self._color,
            "open": self.open,
            "target": self._destination,
            "loaded_target": self._loaded_target,
            "children": [c._to_dict() for c in self.children],
        }

    @classmethod
    def _from_dict(cls, d: dict) -> OutlineItem:
        item = cls(
            title=d.get("title", ""),
            page_index=None if d.get("page_index") is None else d["page_index"] + 1,
            is_bold=d.get("is_bold", False),
            is_italic=d.get("is_italic", False),
            color=d.get("color"),
            open=d.get("open", False),
            destination=d.get("target"),
        )
        # Straight onto the attribute: assigning either public one would mean
        # the caller had chosen a target, and would throw this away.
        item._loaded_target = d.get("loaded_target")
        for child_dict in d.get("children", []):
            item.children.append(cls._from_dict(child_dict))
        return item


class OutlineItemCollection:
    """A container for creating outline items with properties.

    This class is used to create outline items that can be added to an
    :class:`OutlineCollection`. It stores the title, styling, and action
    properties that will be applied to the :class:`OutlineItem` when it is
    appended to a collection.

    Parameters
    ----------
    outlines : OutlineCollection
        The outline collection this item will be added to.

    Attributes
    ----------
    title : str
        The title for this outline item.
    italic : bool
        Whether the title text should be italic.
    bold : bool
        Whether the title text should be bold.
    action : Action
        The action for this outline item.
    """

    __slots__ = (
        "_action",
        "_bold",
        "_children",
        "_italic",
        "_title",
    )

    def __init__(self, outlines: OutlineCollection) -> None:
        self._title: str = ""
        self._italic: bool = False
        self._bold: bool = False
        self._action: object | None = None
        self._children: list[OutlineItemCollection] = []

    @property
    def title(self) -> str:
        """Gets or sets the title for this outline item."""
        return self._title

    @title.setter
    def title(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError("title must be a string")
        self._title = value

    @property
    def italic(self) -> bool:
        """Gets or sets italic flag for the title text of this outline item."""
        return self._italic

    @italic.setter
    def italic(self, value: bool) -> None:
        if not isinstance(value, bool):
            raise TypeError("italic must be a boolean")
        self._italic = bool(value)

    @property
    def bold(self) -> bool:
        """Gets or sets bold flag for the title text of this outline item."""
        return self._bold

    @bold.setter
    def bold(self, value: bool) -> None:
        if not isinstance(value, bool):
            raise TypeError("bold must be a boolean")
        self._bold = bool(value)

    @property
    def action(self) -> object | None:
        """Gets or sets the action for this outline item."""
        return self._action

    @action.setter
    def action(self, value: object | None) -> None:
        self._action = value

    def append(self, item: OutlineItemCollection) -> None:
        """Append an outline item as a child of this item.

        Parameters
        ----------
        item : OutlineItemCollection
            The outline item collection to add as a child.

        Raises
        ------
        TypeError
            If *item* is not an OutlineItemCollection.
        """
        if not isinstance(item, OutlineItemCollection):
            raise TypeError("item must be an OutlineItemCollection")
        self._children.append(item)

    def _to_outline_item(self) -> OutlineItem:
        """Convert this OutlineItemCollection to an OutlineItem."""
        item = OutlineItem(
            title=self._title,
            page_index=None,
            is_bold=self._bold,
            is_italic=self._italic,
            destination=self._action,
        )
        # Add children
        for child in self._children:
            child_item = child._to_outline_item()
            item.add(child_item)
        return item


class OutlineCollection:
    """Top-level collection of :class:`OutlineItem` bookmarks.

    Behaves like a mutable sequence — supports ``add``, ``remove``,
    iteration, ``len``, and index access.
    """

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = ("_items",)


    def __init__(self) -> None:
        self._items: list[OutlineItem] = []

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def add(self, item: OutlineItem | OutlineItemCollection) -> OutlineItem:
        """Append *item* to the collection and return it.

        Parameters
        ----------
        item : OutlineItem or OutlineItemCollection
            The item to add. If an OutlineItemCollection, it will be converted
            to an OutlineItem before adding.

        Raises
        ------
        TypeError
            If *item* is not an OutlineItem or OutlineItemCollection.
        """
        if isinstance(item, OutlineItemCollection):
            item = item._to_outline_item()
        if not isinstance(item, OutlineItem):
            raise TypeError("item must be an OutlineItem or OutlineItemCollection")
        self._items.append(item)
        return item

    def append(self, item: OutlineItem | OutlineItemCollection) -> None:
        """Append *item* to the collection.

        This is an alias for :meth:`add` that returns None instead of the added item.

        Parameters
        ----------
        item : OutlineItem or OutlineItemCollection
            The item to add. If an OutlineItemCollection, it will be converted
            to an OutlineItem before adding.

        Raises
        ------
        TypeError
            If *item* is not an OutlineItem or OutlineItemCollection.
        """
        self.add(item)

    def remove(self, item: OutlineItem) -> None:
        """Remove *item* from the collection.

        Raises
        ------
        ValueError
            If *item* is not present in the collection.
        """
        self._items.remove(item)

    def clear(self) -> None:
        """Remove all items from the collection."""
        self._items.clear()

    def delete(self, title: str | None = None) -> None:
        """Remove outline items from the collection.

        If *title* is ``None``, removes all outline items from the collection.

        If *title* is provided, removes all outline items whose title matches
        *title*.

        Parameters
        ----------
        title : str or None
            The title of the outline items to remove, or ``None`` to remove all
            items.

        Raises
        ------
        ValueError
            If *title* is provided and no outline item with that title exists.
        """
        if title is None:
            self._items.clear()
            return

        original_count = len(self._items)
        self._items = [item for item in self._items if item.title != title]

        if len(self._items) == original_count:
            raise ValueError(f"Outline item with title '{title}' not found")

    # ------------------------------------------------------------------
    # Sequence protocol
    # ------------------------------------------------------------------

    def __iter__(self) -> Iterator[OutlineItem]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __getitem__(self, index: int) -> OutlineItem:
        return self._items[index]

    def __repr__(self) -> str:
        return f"OutlineCollection({self._items!r})"

    # ------------------------------------------------------------------
    # Serialisation helpers (used by SimplePdf)
    # ------------------------------------------------------------------

    def _to_list(self) -> list[dict]:
        return [item._to_dict() for item in self._items]

    @classmethod
    def _from_list(cls, data: list[dict]) -> OutlineCollection:
        col = cls()
        for d in data:
            col._items.append(OutlineItem._from_dict(d))
        return col
