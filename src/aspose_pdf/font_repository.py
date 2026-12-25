"""Font source abstractions and repository used by the text subsystem.

This provides a working font discovery system:

* :class:`FontSource` -- base class with a concrete helper that turns raw
  font bytes into :class:`FontDescriptor` objects by parsing the SFNT
  container (TrueType / OpenType / TrueType Collection).
* :class:`FolderFontSource` / :class:`FileFontSource` -- discover fonts from
  the filesystem.
* :class:`MemoryFontSource` -- expose fonts supplied as in-memory bytes.
* :class:`SystemFontSource` -- discover fonts from common platform
  directories.
* :class:`FontRepository` -- aggregate sources, resolve fonts by name, and
  return embeddable font bytes.

Discovery never raises on malformed font files; unreadable or unparseable
entries are skipped (folder sources) or fall back to file-name metadata.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import ClassVar

from aspose_pdf.engine.sfnt import parse_faces
from aspose_pdf.exceptions import FontEmbeddingException
from aspose_pdf.font_registry import FontDescriptor, FontRegistry

__all__ = [
    "FileFontSource",
    "FolderFontSource",
    "FontDescriptor",
    "FontRepository",
    "FontSource",
    "MemoryFontSource",
    "SystemFontSource",
]

# Recognised font file extensions mapped to a fallback type label used when
# the container cannot be parsed (e.g. compressed WOFF/WOFF2 wrappers).
_FONT_EXTENSIONS = {
    ".otf": "OpenType",
    ".ttc": "TrueTypeCollection",
    ".ttf": "TrueType",
    ".woff": "WOFF",
    ".woff2": "WOFF2",
}
class classproperty:
    """Descriptor that provides a property-like interface for class methods.

    This allows defining class-level properties similar to instance properties
    but accessible directly on the class (e.g., ClassName.property).
    The property is read-only: assignment raises ``AttributeError``.
    """

    def __init__(self, fget):
        self.fget = fget
        self.__doc__ = fget.__doc__

    def __get__(self, obj, objtype=None):
        if objtype is None:
            objtype = type(obj)
        return self.fget(objtype)

    def __set__(self, obj, value):
        # This is called when setting on an instance, not on the class
        # For class-level assignment, we use the metaclass's __setattr__
        raise AttributeError(f"cannot set attribute on '{type(obj).__name__}' instance")


class _FontRepositoryMeta(type):
    """Metaclass for FontRepository that makes font_bytes read-only."""

    def __setattr__(cls, name, value):
        if name == "font_bytes":
            raise AttributeError("cannot set attribute 'font_bytes' on 'FontRepository'")
        super().__setattr__(name, value)





class FontSource:
    """Base class for external font providers.

    Subclasses implement :meth:`get_font_definitions`. The base class also
    provides :meth:`_descriptors_from_bytes`, which parses an SFNT font
    program into one descriptor per contained face.
    """

    def __init__(self, priority: int = 0) -> None:
        self.priority = priority

    def get_font_definitions(self) -> list[FontDescriptor]:
        raise NotImplementedError(
            "Font discovery is not implemented by this base class; subclasses "
            "must implement get_font_definitions()"
        )

    @staticmethod
    def _descriptors_from_bytes(
        data: bytes,
        *,
        path: str | None = None,
        fallback_name: str | None = None,
        fallback_type: str | None = None,
        store_data: bool = False,
    ) -> list[FontDescriptor]:
        """Build descriptors for every face contained in *data*.

        If the SFNT container cannot be parsed (e.g. WOFF), a single fallback
        descriptor is produced from *fallback_name* / *fallback_type* when
        available.
        """
        payload = data if store_data else None
        faces = parse_faces(data)
        descriptors: list[FontDescriptor] = []
        for index, face in enumerate(faces):
            name = face.best_name or fallback_name
            if not name:
                continue
            descriptors.append(
                FontDescriptor(
                    name=name,
                    font_type=face.font_type,
                    is_embedded=False,
                    is_standard=False,
                    path=path,
                    face_index=index,
                    family_name=face.family_name or None,
                    subfamily_name=face.subfamily_name or None,
                    full_name=face.full_name or None,
                    postscript_name=face.postscript_name or None,
                    data=payload,
                )
            )

        if descriptors:
            return descriptors

        if fallback_name:
            return [
                FontDescriptor(
                    name=fallback_name,
                    font_type=fallback_type or "Unknown",
                    is_embedded=False,
                    is_standard=False,
                    path=path,
                    data=payload,
                )
            ]
        return []


class FileFontSource(FontSource):
    """Discover the font(s) contained in a single file."""

    def __init__(self, file_path: str | os.PathLike[str], priority: int = 0) -> None:
        super().__init__(priority=priority)
        self.file_path = str(file_path)

    def get_font_definitions(self) -> list[FontDescriptor]:
        path = Path(self.file_path)
        if not path.is_file():
            return []
        fallback_type = _FONT_EXTENSIONS.get(path.suffix.lower())
        try:
            data = path.read_bytes()
        except OSError:
            return []
        return self._descriptors_from_bytes(
            data,
            path=str(path),
            fallback_name=path.stem,
            fallback_type=fallback_type,
        )


class FolderFontSource(FontSource):
    """Collect fonts from a directory (optionally recursing into subfolders)."""

    def __init__(
        self,
        folder_path: str | os.PathLike[str],
        priority: int = 0,
        *,
        scan_subdirectories: bool = False,
    ) -> None:
        super().__init__(priority=priority)
        self.folder_path = str(folder_path)
        self.scan_subdirectories = scan_subdirectories

    def get_font_definitions(self) -> list[FontDescriptor]:
        folder = Path(self.folder_path)
        if not folder.is_dir():
            return []
        paths = (
            folder.rglob("*") if self.scan_subdirectories else folder.iterdir()
        )
        definitions: list[FontDescriptor] = []
        for path in sorted(paths):
            if not path.is_file():
                continue
            if path.suffix.lower() not in _FONT_EXTENSIONS:
                continue
            definitions.extend(FileFontSource(path).get_font_definitions())
        return definitions


class MemoryFontSource(FontSource):
    """Expose a font program supplied as in-memory bytes."""

    def __init__(
        self,
        font_data: bytes,
        priority: int = 0,
        *,
        name: str | None = None,
    ) -> None:
        super().__init__(priority=priority)
        self.font_data = font_data if isinstance(font_data, bytes) else bytes(font_data)
        self.name = name

    @property
    def font_bytes(self) -> bytes:
        """Return the font file byte array.

        This property is a compatibility alias for ``font_data``, provided for
        porting code from Aspose.PDF for .NET which uses the name ``FontBytes``.
        Reading returns the same bytes object as :attr:`font_data`.
        Assigning to this property is not supported and raises ``AttributeError``.
        """
        return self.font_data

    def get_font_definitions(self) -> list[FontDescriptor]:
        return self._descriptors_from_bytes(
            self.font_data,
            path=None,
            fallback_name=self.name or "MemoryFont",
            fallback_type="Unknown",
            store_data=True,
        )


class SystemFontSource(FontSource):
    """Collect fonts from common system font directories."""

    def __init__(self, priority: int = 0) -> None:
        super().__init__(priority=priority)

    @staticmethod
    def _directories() -> list[str]:
        if os.name == "nt":
            windir = os.environ.get("WINDIR", r"C:\Windows")
            local = os.environ.get("LOCALAPPDATA", "")
            dirs = [os.path.join(windir, "Fonts")]
            if local:
                dirs.append(os.path.join(local, "Microsoft", "Windows", "Fonts"))
            return dirs
        return [
            "/usr/share/fonts",
            "/usr/local/share/fonts",
            "/Library/Fonts",
            "/System/Library/Fonts",
            # macOS keeps downloadable system fonts (PingFang, Hiragino and
            # the rest of the CJK families) here once the user installs them.
            "/System/Library/AssetsV2",
            os.path.expanduser("~/.fonts"),
            os.path.expanduser("~/.local/share/fonts"),
            os.path.expanduser("~/Library/Fonts"),
        ]

    def get_font_definitions(self) -> list[FontDescriptor]:
        definitions: list[FontDescriptor] = []
        for directory in self._directories():
            source = FolderFontSource(directory, scan_subdirectories=True)
            definitions.extend(source.get_font_definitions())
        return definitions


class FontRepository(metaclass=_FontRepositoryMeta):
    """Aggregate font sources and resolve fonts by name."""

    _sources: ClassVar[list[FontSource]] = [SystemFontSource()]
    _registry: ClassVar[FontRegistry] = FontRegistry()

    @classmethod
    def add_source(cls, source: FontSource) -> None:
        """Register *source*; sources are queried highest-priority first."""
        cls._sources.append(source)
        cls._sources.sort(key=lambda item: item.priority, reverse=True)

    @classmethod
    def clear_sources(cls) -> None:
        """Remove all registered sources (including the system source)."""
        cls._sources = []

    @classmethod
    def reset_sources(cls) -> None:
        """Restore the default source list (system fonts only)."""
        cls._sources = [SystemFontSource()]

    @classmethod
    def get_sources(cls) -> list[FontSource]:
        """Return the registered sources in query order."""
        return list(cls._sources)

    @classmethod
    def get_available_fonts(cls) -> list[FontDescriptor]:
        """Return all discoverable fonts, de-duplicated across sources."""
        fonts: list[FontDescriptor] = []
        seen: set[tuple[str, str, int]] = set()
        for source in cls._sources:
            for descriptor in source.get_font_definitions():
                key = (
                    descriptor.name.casefold(),
                    descriptor.font_type,
                    descriptor.face_index,
                )
                if key in seen:
                    continue
                seen.add(key)
                fonts.append(descriptor)
        return fonts

    @classmethod
    def find_font(cls, font_name: str) -> FontDescriptor | None:
        """Resolve *font_name* against registered sources, then standards."""
        query = font_name.strip()
        if not query:
            return None
        for descriptor in cls.get_available_fonts():
            if descriptor.matches(query):
                return descriptor
        return cls._registry.search_font_by_name(query)

    # Backwards-compatible alias.
    @classmethod
    def search(cls, font_name: str) -> FontDescriptor | None:
        return cls.find_font(font_name)

    @classproperty
    def font_bytes(cls) -> bytes | None:
        """Return embeddable font bytes for the default fallback font.

        This is a class property alias for calling :meth:`open_font` with
        the standard fallback font name (``'Arial'``).

        Returns the same value as ``open_font('Arial')``, which may be
        ``None`` if no backing program is available for the font.

        Read-only: assignment raises ``AttributeError``.
        """
        return cls.open_font('Arial')


    @classmethod
    def open_font(cls, font_name_or_stream: str | object | None = None, font_type: str | None = None, *, font_name: str | None = None) -> bytes | FontDescriptor | None:
        """Return embeddable font bytes for *font_name*, or ``None``.

        This method has two overloads:

        * ``open_font(font_name)`` - Return embeddable font bytes for a named font.
        * ``open_font(font_stream, font_type)`` - Return a :class:`FontDescriptor` for a font from a stream.

        For the first overload, standard-font matches that have no backing program return ``None``.

        For the second overload, *font_stream* should be a file-like object with a ``read()`` method,
        and *font_type* should be one of the :class:`FontTypes` constants (``TTF`` or ``OTF``).

        Args:
            font_name_or_stream: Either a font name string, or a file-like object containing font data.
            font_type: The font type when using the stream overload (one of :class:`FontTypes` constants).
                Not used when the first argument is a string.
            font_name: Keyword-only argument for backward compatibility with the string overload.

        Returns:
            For the string overload: the embeddable font bytes, or ``None`` if the font cannot be loaded.
            For the stream overload: a :class:`FontDescriptor` for the font, or ``None`` if the font cannot be loaded.

        Raises:
            TypeError: If font_type is None when using the stream overload, or if font_name_or_stream
                is not a string or file-like object.
        """
        # Handle font_name keyword argument for backward compatibility
        # If font_name is provided, use it instead of font_name_or_stream
        if font_name is not None:
            font_name_or_stream = font_name

        # Overload 1: open_font(font_name) - backward compatible
        if isinstance(font_name_or_stream, str):
            descriptor = cls.find_font(font_name_or_stream)
            if descriptor is None:
                return None
            try:
                return descriptor.get_font_bytes()
            except FontEmbeddingException:
                return None

        # Overload 2: open_font(font_stream, font_type)
        if font_type is None:
            raise TypeError("font_type must be specified when passing a stream to open_font()")

        # Read font data from stream
        if hasattr(font_name_or_stream, 'read'):
            font_data = font_name_or_stream.read()
        elif isinstance(font_name_or_stream, bytes):
            font_data = font_name_or_stream
        else:
            raise TypeError(
                f"font_stream must be a file-like object or bytes, got {type(font_name_or_stream).__name__}"
            )

        # Create a MemoryFontSource with the font data
        source = MemoryFontSource(font_data, name="StreamFont")
        descriptors = source.get_font_definitions()

        if not descriptors:
            return None

        # Return the FontDescriptor (not bytes) for the stream overload
        return descriptors[0]
