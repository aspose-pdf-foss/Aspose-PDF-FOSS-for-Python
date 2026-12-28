"""Typed read model for document-level file attachments (embedded files)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

__all__ = ["AF_RELATIONSHIPS", "FileSpecification"]

#: Valid ``/AFRelationship`` values for an associated file (ISO 32000-2 Table 45).
AF_RELATIONSHIPS: frozenset[str] = frozenset(
    {
        "Source",
        "Data",
        "Alternative",
        "Supplement",
        "EncryptedPayload",
        "FormData",
        "Schema",
        "Unspecified",
    }
)


@dataclass(frozen=True)
class FileSpecification:
    """An embedded file (``/Filespec``) with typed metadata.

    Returned by :attr:`aspose_pdf.Document.embedded_files` or a file attachment
    annotation's ``file_specification``; also accepted by
    ``page.annotations.add_file_attachment``. :attr:`contents` holds
    the decoded file bytes; the remaining fields surface the metadata stored with
    the embedded file. Any of them is ``None`` when the producer omitted it (or
    when the attachment was added without that metadata).

    The ``FileSpecification`` constructor supports multiple signatures for flexibility:

    - ``FileSpecification()`` - no args, all fields are empty/None
    - ``FileSpecification(name, contents)`` - name and raw file contents (backward compatible)
    - ``FileSpecification(name, contents, description)`` - name, contents, and description
    - ``FileSpecification(file_path)`` - file path, reads the file contents
    - ``FileSpecification(file_path, description)`` - file path with description

    When the first argument is an existing file path, it is treated as a file path
    and contents are read from disk. When the first argument is not a file path,
    it is treated as a file name, and the second argument must be bytes or bytearray.
    """

    name: str
    contents: bytes
    mime_type: str | None = None
    description: str | None = None
    creation_date: datetime | None = None
    mod_date: datetime | None = None
    relationship: str | None = None
    """The associated-file relationship (``/AFRelationship``), e.g. ``"Data"`` or
    ``"Source"``. ``None`` when the attachment uses the default ``Unspecified``."""

    def __init__(
        self,
        arg1: str | bytes | bytearray | Path | None = None,
        arg2: str | bytes | bytearray | None = None,
        **kwargs: str | bytes | bytearray | datetime,
    ) -> None:
        """Initialize a FileSpecification.

        The constructor supports multiple call patterns:

        1. No arguments: ``FileSpecification()`` - creates an empty specification.
        2. Name and bytes: ``FileSpecification(name, contents)`` - for backward compatibility.
        3. Name, bytes, and description: ``FileSpecification(name, contents, description)``.
        4. File path: ``FileSpecification(file_path)`` - reads the file contents.
        5. FileSpecification(file_path, description)`` - file path with description.

        When the first argument is an existing file path, it is treated as a file path
        and contents are read from disk. When the first argument is not a file path,
        it is treated as a file name, and the second argument must be bytes or bytearray.

        Args:
            arg1: Path (str/Path), bytes/bytearray stream, or name (str)
            arg2: Description (str), contents (bytes/bytearray), or None
            **kwargs: Additional metadata (mime_type, description, creation_date, mod_date, relationship)

        Raises:
            TypeError: For invalid argument combinations or types
            FileNotFoundError: If a path is provided and the file doesn't exist
        """
        # Handle no-arg case - only when there are NO args AND NO keyword args for name/contents
        if arg1 is None and arg2 is None and "name" not in kwargs and "contents" not in kwargs:
            object.__setattr__(self, "name", "")
            object.__setattr__(self, "contents", b"")
            object.__setattr__(self, "mime_type", kwargs.get("mime_type"))
            object.__setattr__(self, "description", kwargs.get("description"))
            object.__setattr__(self, "creation_date", kwargs.get("creation_date"))
            object.__setattr__(self, "mod_date", kwargs.get("mod_date"))
            object.__setattr__(self, "relationship", kwargs.get("relationship"))
            self.__post_init__()
            return

        # Check if name and contents are provided as keyword arguments (backward compatibility)
        name_kw = kwargs.pop("name", None)
        contents_kw = kwargs.pop("contents", None)
        if name_kw is not None and contents_kw is not None:
            # Backward compatibility: FileSpecification(name=..., contents=..., **kwargs)
            effective_name = name_kw
            file_contents = contents_kw
            effective_description = kwargs.get("description")
        else:
            # Determine argument types for positional args
            arg1_is_path = isinstance(arg1, (str, Path))
            arg1_is_bytes = isinstance(arg1, (bytes, bytearray))
            arg1_is_str = isinstance(arg1, str)
            arg2_is_str = isinstance(arg2, str) if arg2 is not None else False
            arg2_is_bytes = isinstance(arg2, (bytes, bytearray)) if arg2 is not None else False

            # Check if arg1 is an existing file path
            if arg1_is_path:
                path_obj = Path(arg1)
                if path_obj.exists() and path_obj.is_file():
                    # FileSpecification(file_path) or FileSpecification(file_path, description)
                    file_contents = path_obj.read_bytes()
                    effective_name = path_obj.name

                    if arg2 is None:
                        # FileSpecification(file_path)
                        effective_description = kwargs.get("description")
                    elif arg2_is_str:
                        # FileSpecification(file_path, description)
                        effective_description = arg2
                    else:
                        raise TypeError(
                            f"Second argument must be a description string, got {type(arg2).__name__}"
                        )
                else:
                    # File doesn't exist - use arg1 as name (treat as FileSpecification(name, bytes))
                    if arg2_is_bytes:
                        effective_name = str(arg1)
                        file_contents = bytes(arg2)
                        effective_description = kwargs.get("description")
                    elif arg2_is_str:
                        # This is an invalid call - string as second arg when first is not a file
                        raise TypeError("contents must be bytes or bytearray")
                    else:
                        raise TypeError(
                            f"File not found: {arg1}, and second argument is not bytes"
                        )
            elif arg1_is_bytes:
                # FileSpecification(stream, name, ...) pattern
                if arg2 is None or not arg2_is_str:
                    raise TypeError(
                        f"Second argument must be a name string, got {type(arg2).__name__ if arg2 is not None else 'None'}"
                    )
                effective_name = arg2
                file_contents = bytes(arg1)
                effective_description = kwargs.get("description")
            elif arg1_is_str:
                # arg1 is a string (potential name), check if arg2 is bytes
                if arg2_is_bytes:
                    # FileSpecification(name, contents)
                    effective_name = arg1
                    file_contents = bytes(arg2)
                    effective_description = kwargs.get("description")
                elif arg2_is_str:
                    # Both are strings - could be FileSpecification(name, description) which is invalid
                    # or FileSpecification(file_path, description) where file_path doesn't exist
                    # The reference API expects file to be an existing path. If it doesn't exist,
                    # this is treated as an error.
                    raise TypeError("contents must be bytes or bytearray")
                else:
                    # arg1 is name, arg2 is None - need bytes for contents
                    raise TypeError("contents must be provided when name is given")
            else:
                # arg1 is not a string, bytes, or Path - let __post_init__ validate
                effective_name = arg1
                effective_description = kwargs.get("description")
                if arg2_is_bytes:
                    file_contents = bytes(arg2)
                elif arg2_is_str:
                    # This is ambiguous - treat as invalid
                    file_contents = arg2  # Will be validated in __post_init__
                else:
                    file_contents = arg2 if arg2 is not None else b""

        # Set attributes
        object.__setattr__(self, "name", effective_name)
        object.__setattr__(self, "contents", file_contents)
        object.__setattr__(self, "mime_type", kwargs.get("mime_type"))
        object.__setattr__(self, "description", effective_description)
        object.__setattr__(self, "creation_date", kwargs.get("creation_date"))
        object.__setattr__(self, "mod_date", kwargs.get("mod_date"))
        object.__setattr__(self, "relationship", kwargs.get("relationship"))

        # Manually call __post_init__ since we override __init__
        self.__post_init__()

        # Validate that no unknown keyword arguments were passed
        # Known metadata fields are: mime_type, description, creation_date, mod_date, relationship
        # We've already handled name and contents above. Pop the remaining known ones to avoid error.
        kwargs.pop("mime_type", None)
        kwargs.pop("description", None)
        kwargs.pop("creation_date", None)
        kwargs.pop("mod_date", None)
        kwargs.pop("relationship", None)
        if kwargs:
            raise TypeError(f"FileSpecification() got unexpected keyword argument(s): {', '.join(repr(k) for k in kwargs)}")

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not isinstance(self.contents, (bytes, bytearray)):
            raise TypeError("contents must be bytes or bytearray")
        object.__setattr__(self, "contents", bytes(self.contents))

    @property
    def size(self) -> int:
        """The size of :attr:`contents` in bytes."""
        return len(self.contents)

    def save(self, path: str | Path) -> Path:
        """Write the decoded attachment bytes to *path*, replacing it in one step.

        Returns
        -------
        pathlib.Path
            The path that was written (after resolving symlinks).
        """
        from aspose_pdf.engine.file_output import write_file_atomically

        return write_file_atomically(path, self.contents)
