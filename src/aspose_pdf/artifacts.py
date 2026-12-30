"""Background artifacts: images that appear on page backgrounds.

This module provides the BackgroundArtifact class for adding background images
to PDF pages, the ArtifactCollection class for managing artifacts on a page,
and the Artifact class representing PDF Artifact objects.
"""

from __future__ import annotations

import io
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from aspose_pdf.annotations import Annotation
    from aspose_pdf.pages import Page

from aspose_pdf.engine.cos import PdfArray, PdfDictionary, PdfName, PdfNumber

__all__ = ["Artifact", "ArtifactCollection", "BackgroundArtifact"]


class ArtifactType(str, Enum):  # noqa: UP042
    """The high-level category of an artifact.

    These values match the PDF standard's /Type entry for artifacts
    (ISO 32000-1 14.8.2.2).

    Attributes
    ----------
    PAGINATION : str
        Running matter that repeats on multiple pages (header, footer, etc.).
    LAYOUT : str
        Page layout elements like background patterns or decorative rules.
    PAGE : str
        Page-specific decoration.
    """

    PAGINATION = "Pagination"
    LAYOUT = "Layout"
    PAGE = "Page"


class ArtifactSubtype(str, Enum):  # noqa: UP042
    """The specific kind of artifact within its type.

    These values match the PDF standard's /Subtype entry for artifacts.

    Attributes
    ----------
    HEADER : str
        Header area, typically at the top of the page.
    FOOTER : str
        Footer area, typically at the bottom of the page.
    WATERMARK : str
        A background mark like a draft notice or copyright.
    BACKGROUND : str
        Background image or pattern for the page.
    PAGE_NUMBER : str
        Page number indicator.
    COVER : str
        Document cover page.
    """

    HEADER = "Header"
    FOOTER = "Footer"
    WATERMARK = "Watermark"
    BACKGROUND = "Background"
    PAGE_NUMBER = "PageNumber"
    COVER = "Cover"


class BackgroundArtifact:
    """A background image that can be added to a page.

    A BackgroundArtifact represents an image that will be drawn as the
    background of a page when appended to the page's artifacts collection.

    Constructors
    ----------
    BackgroundArtifact()
        Creates a new BackgroundArtifact with no image set.

    Attributes
    ----------
    background_image : bytes or None
        The background image data. Can be bytes, a file path string, or
        a file-like object.
    background_color : Color or None
        The background color to fill before the image is drawn. If None,
        the background is transparent.
    opacity : float
        The opacity of the artifact, from 0.0 (fully transparent) to 1.0
        (fully opaque). Default is 1.0.
    """

    __slots__ = ("_background_color", "_image_data", "_image_path", "_opacity")

    def __init__(self) -> None:
        """Create a new BackgroundArtifact with no image.

        The background_image property must be set before appending the artifact
        to a page's artifacts collection.

        The background_color property can be set to fill the background with
        a solid color before the background image is drawn.

        The opacity property controls the transparency of the artifact when
        drawn on the page.
        """
        self._image_data: bytes | None = None
        self._image_path: str | None = None
        self._background_color: Any = None
        self._opacity: float = 1.0

    @property
    def opacity(self) -> float:
        """Get the opacity of the background artifact.

        Returns the current opacity value, which controls how transparent
        or opaque the artifact appears when drawn on the page. Values
        range from 0.0 (fully transparent) to 1.0 (fully opaque).

        Returns
        -------
        float
            The opacity value, between 0.0 and 1.0.
        """
        return self._opacity

    @opacity.setter
    def opacity(self, value: float) -> None:
        """Set the opacity of the background artifact.

        Parameters
        ----------
        value : float
            The opacity value, between 0.0 (fully transparent) and 1.0
            (fully opaque).

        Raises
        ------
        TypeError
            If value is not a number.
        ValueError
            If value is not between 0.0 and 1.0.
        """
        if not isinstance(value, (int, float)):
            raise TypeError(f"opacity must be a number, got {type(value).__name__}")
        if value < 0.0 or value > 1.0:
            raise ValueError("opacity must be between 0.0 and 1.0")
        self._opacity = float(value)

    @property
    def background_image(self) -> bytes | None:
        """Get the background image data.

        Returns the image data that was set via the background_image setter.
        Returns None if no image has been set.

        The image data can be:
        - bytes: raw image bytes
        - str: a file path (read on append)
        - io.BytesIO: a file-like object (read on append)

        Returns
        -------
        bytes or None
            The stored image data, or None if not set.
        """
        return self._image_data

    @background_image.setter
    def background_image(self, value: Any) -> None:
        """Set the background image.

        The image can be provided as:
        - bytes: raw image bytes (PNG, JPEG, etc.)
        - str or Path: a file path to an image file
        - io.BytesIO: a file-like object containing image data

        Parameters
        ----------
        value : bytes, str, Path, or io.BytesIO
            The image data to use as the background.

        Raises
        ------
        TypeError
            If value is not one of the accepted types.
        """
        if isinstance(value, bytes):
            self._image_data = value
            self._image_path = None
        elif isinstance(value, (str, Path)):
            self._image_data = None
            self._image_path = str(value)
        elif isinstance(value, io.BytesIO):
            self._image_data = value.read()
            self._image_path = None
        elif hasattr(value, "read") and callable(value.read):
            # Support file-like objects
            self._image_data = value.read()
            self._image_path = None
        else:
            raise TypeError(
                f"background_image must be bytes, str, Path, or BytesIO, "
                f"got {type(value).__name__}"
            )

    @property
    def background_color(self) -> Any:
        """Get or set the background color of the background artifact.

        Returns the current :class:`~aspose_pdf.color.Color` used for the
        background, or ``None`` if no background color is set.

        When setting a :class:`~aspose_pdf.color.Color`, the color is stored
        and will be used to fill the background before the background image
        is drawn when the artifact is appended to a page.

        Example:
            >>> artifact = BackgroundArtifact()
            >>> artifact.background_color = Color.dark_khaki

        Returns
        -------
        Color or None
            The stored :class:`~aspose_pdf.color.Color`, or ``None`` if no
            background color has been set.
        """
        return self._background_color

    @background_color.setter
    def background_color(self, value: Any) -> None:
        """Set background color with a :class:`~aspose_pdf.color.Color` or None.

        Args:
            value: A :class:`~aspose_pdf.color.Color` instance, or any value
                accepted by :func:`~aspose_pdf.engine.content_authoring.normalize_color`
                (e.g., Color, tuple, hex string), or ``None`` to clear the
                background color.

        Raises:
            TypeError: If ``value`` is not a valid color representation or ``None``.
        """
        from aspose_pdf.color import Color

        if value is None:
            self._background_color = None
        elif isinstance(value, Color):
            self._background_color = value
        else:
            # Try to normalize the value - this will validate it and convert it to a Color
            from aspose_pdf.engine.content_authoring import normalize_color
            try:
                normalized = normalize_color(value)
                # Create a Color instance from the normalized components
                if len(normalized) == 1:
                    self._background_color = Color.gray(normalized[0])
                elif len(normalized) == 3:
                    self._background_color = Color.rgb(normalized[0], normalized[1], normalized[2])
                elif len(normalized) == 4:
                    self._background_color = Color.cmyk(normalized[0], normalized[1], normalized[2], normalized[3])
                else:
                    raise TypeError(
                        f"background_color must be a valid color, got {type(value).__name__}"
                    )
            except Exception as e:
                raise TypeError(
                    f"background_color must be a valid color representation, got {type(value).__name__}: {e}"
                )


class Artifact:
    """Represents a PDF Artifact object.

    An artifact is content that is not part of the document's main content
    flow but is part of the page's presentation - such as watermarks,
    headers, footers, backgrounds, etc.

    Constructors
    ----------
    Artifact(artifact_type, artifact_subtype)
        Creates a new Artifact with the specified type and subtype.

    Parameters
    ----------
    artifact_type : str or ArtifactType
        The high-level category of the artifact (e.g., "Pagination", "Layout").
    artifact_subtype : str or ArtifactSubtype, optional
        The specific subtype of the artifact (e.g., "Header", "Watermark").

    Examples
    --------
    Creating a watermark artifact::

        artifact = Artifact("Pagination", "Watermark")

    Notes
    -----
    This class provides a high-level interface for working with PDF artifacts.
    When artifacts are read from a PDF file, they are returned as Artifact
    instances that wrap the underlying annotation data.
    """

    # Nested enum classes for compatibility with Aspose.PDF .NET API
    # These are class-level references to the module-level enums
    ArtifactType = ArtifactType
    ArtifactSubtype = ArtifactSubtype

    __slots__ = ("_annotation", "_artifact_subtype", "_artifact_type")

    def __init__(
        self,
        artifact_type: ArtifactType | str,
        artifact_subtype: ArtifactSubtype | str | None = None,
    ) -> None:
        """Initialize Artifact.

        Parameters
        ----------
        artifact_type : ArtifactType or str
            The artifact type (e.g., ArtifactType.PAGINATION or "Pagination").
        artifact_subtype : ArtifactSubtype, str, or None
            The artifact subtype (e.g., ArtifactSubtype.WATERMARK or "Watermark").
        """
        # Validate and normalize artifact_type (can be enum or string)
        if isinstance(artifact_type, ArtifactType):
            self._artifact_type = artifact_type
        elif isinstance(artifact_type, str):
            # Accept either member name (PAGINATION) or value (Pagination)
            if artifact_type not in ArtifactType.__members__:
                # Try to find by value
                found = False
                for member in ArtifactType:
                    if member.value == artifact_type:
                        self._artifact_type = member
                        found = True
                        break
                if not found:
                    raise ValueError(
                        f"Invalid artifact_type '{artifact_type}'. "
                        f"Must be one of: {list(ArtifactType.__members__.keys())} "
                        f"or values: {[e.value for e in ArtifactType]}"
                    )
            else:
                self._artifact_type = ArtifactType(artifact_type)
        else:
            raise TypeError(
                f"artifact_type must be ArtifactType or str, got {type(artifact_type).__name__}"
            )

        # Validate and normalize artifact_subtype (can be enum, string, or None)
        if artifact_subtype is None:
            self._artifact_subtype = None
        elif isinstance(artifact_subtype, ArtifactSubtype):
            self._artifact_subtype = artifact_subtype
        elif isinstance(artifact_subtype, str):
            # Accept either member name (WATERMARK) or value (Watermark)
            if artifact_subtype not in ArtifactSubtype.__members__:
                # Try to find by value
                found = False
                for member in ArtifactSubtype:
                    if member.value == artifact_subtype:
                        self._artifact_subtype = member
                        found = True
                        break
                if not found:
                    raise ValueError(
                        f"Invalid artifact_subtype '{artifact_subtype}'. "
                        f"Must be one of: {list(ArtifactSubtype.__members__.keys())} "
                        f"or values: {[e.value for e in ArtifactSubtype]}"
                    )
            else:
                self._artifact_subtype = ArtifactSubtype(artifact_subtype)
        else:
            raise TypeError(
                f"artifact_subtype must be ArtifactSubtype, str, or None, got {type(artifact_subtype).__name__}"
            )

        # _annotation is set when wrapping an existing annotation
        self._annotation: Annotation | None = None

    @property
    def type(self) -> ArtifactType | None:
        """Get the artifact type.

        Returns the high-level category of this artifact.

        Returns
        -------
        ArtifactType or None
            The artifact type (e.g., ArtifactType.PAGINATION), or None if not set.
        """
        return self._artifact_type

    @property
    def subtype(self) -> ArtifactSubtype | None:
        """Get the artifact subtype.

        Returns the specific subtype of this artifact, or None if not set.

        Returns
        -------
        ArtifactSubtype or None
            The artifact subtype (e.g., ArtifactSubtype.WATERMARK), or None.
        """
        return self._artifact_subtype

    @classmethod
    def _from_annotation(cls, annotation: Annotation) -> Artifact:
        """Create an Artifact from an existing Annotation.

        This class method extracts the artifact type and subtype from
        the annotation's properties and returns a new Artifact instance.

        Parameters
        ----------
        annotation : Annotation
            The annotation to wrap.

        Returns
        -------
        Artifact
            An Artifact instance with type and subtype from the annotation.
        """
        # Extract artifact type from annotation properties
        props = annotation.properties
        type_val = props.get("Type") or props.get("artifact_type")

        # Extract artifact subtype from annotation properties
        subtype_val = props.get("Subtype") or props.get("subtype")

        # Handle None/empty values for Type/Subtype properties
        # When artifact is created without Type/Subtype, use None
        type_str = type_val if isinstance(type_val, str) and type_val else None
        subtype_str = subtype_val if isinstance(subtype_val, str) and subtype_val else None

        # Create the artifact without calling __init__ to avoid validation
        artifact = cls.__new__(cls)
        artifact._artifact_type = ArtifactType(type_str) if type_str else None  # type: ignore
        artifact._artifact_subtype = ArtifactSubtype(subtype_str) if subtype_str else None
        artifact._annotation = annotation
        return artifact

    def __repr__(self) -> str:
        """Return a string representation of the artifact.

        Returns
        -------
        str
            A string representation of the Artifact.
        """
        subtype_str = f", subtype={self._artifact_subtype!r}" if self._artifact_subtype else ""
        return f"Artifact(artifact_type={self._artifact_type!r}{subtype_str})"


class ArtifactCollection:
    """Collection of artifacts (annotations) on a page.

    This collection manages artifact annotations on a page, including
    BackgroundArtifact instances.

    Methods
    -------
    append(artifact)
        Add an artifact to the page.
    delete(index)
        Remove an artifact from the page.
    """

    __slots__ = ("_page",)

    def __init__(self, page: Page) -> None:
        """Initialize the collection with a page reference.

        Parameters
        ----------
        page : Page
            The page whose artifacts this collection manages.
        """
        self._page = page

    def append(self, artifact: BackgroundArtifact) -> None:
        """Add a BackgroundArtifact to the page as a background annotation.

        The artifact's background_image is read (if it's a file path) and
        added to the page as an annotation with Subtype='Artifact'. The
        annotation's appearance stream contains the image drawn in the
        annotation's rectangle. If background_color is set, it is filled
        before the image is drawn, and stored in the annotation's /C entry.

        Parameters
        ----------
        artifact : BackgroundArtifact
            The artifact to add. Must have either background_image set,
            or background_color set (to add a solid color background).
            If only background_color is set, a color-only appearance stream
            is created without embedding an image, resulting in smaller PDFs.

        Raises
        ------
        TypeError
            If artifact is not a BackgroundArtifact.
        ValueError
            If artifact.background_image is None and artifact.background_color is None.
        """
        if not isinstance(artifact, BackgroundArtifact):
            raise TypeError(
                f"append() expects BackgroundArtifact, got {type(artifact).__name__}"
            )

        # Read the image data
        image_data = artifact._image_data
        image_path = artifact._image_path

        # Read from file if path is set
        if image_data is None and image_path is not None:
            image_data = Path(image_path).read_bytes()

        # Determine if we have a real image or are using background_color only
        # A real image is set if:
        # 1. image_path is set (file path) - OR -
        # 2. image_data is set to something other than None
        has_real_image = image_path is not None or image_data is not None

        # Get the document and engine
        document = self._page._document
        document._ensure_not_disposed()
        engine = document._engine_pdf
        if engine is None:
            raise ValueError("Document has no engine")

        engine._ensure_cos()
        if engine._cos_doc is None:
            raise ValueError("COS document required")

        # Get page rectangle for annotation bounds
        page_rect = self._page.rect
        x0, y0, x1, y1 = page_rect

        # Calculate dimensions - use page width for artifacts
        margin = 0.0
        target_width = x1 - x0 - margin * 2

        if has_real_image:
            # Read the image to get its dimensions
            try:
                from aspose_pdf.engine.simple_pdf import prepare_image
                prepared = prepare_image(image_data, limits=engine._load_limits, budget=engine._load_budget)
            except Exception:
                raise ValueError("Failed to prepare image data")

            img_width = float(prepared.width)
            img_height = float(prepared.height)

            if img_width > 0:
                scale = target_width / img_width
                draw_width = target_width
                draw_height = img_height * scale
            else:
                draw_width = 100
                draw_height = 100

            # Create image XObject for real images
            image_xobject = engine._register_image_xobject(prepared)
        else:
            # No real image - use full page dimensions
            draw_width = x1 - x0
            draw_height = y1 - y0
            image_xobject = None

        # Ensure at least one of image or color is set
        if not has_real_image and artifact._background_color is None:
            raise ValueError(
                "BackgroundArtifact must have either background_image or background_color set before appending"
            )

        # Build the appearance stream content
        # If background_color is set, fill the background first
        from aspose_pdf.engine.content_authoring import format_number, normalize_color
        content_parts = []

        # Add opacity ExtGState if opacity < 1.0
        opacity = artifact._opacity
        ext_gstates: dict[str, dict[str, Any]] = {}
        if opacity < 1.0:
            ext_gstates["GS0"] = {"ca": opacity, "CA": opacity}
            # Apply opacity before drawing
            content_parts.append(b"/GS0 gs\n")

        if artifact._background_color is not None:
            # Normalize the color to 1, 3, or 4 components
            bg_color = normalize_color(artifact._background_color)
            # Add color operator based on color space
            if len(bg_color) == 1:
                content_parts.append(f"{bg_color[0]:g} g\n".encode("ascii"))
            elif len(bg_color) == 3:
                content_parts.append(f"{bg_color[0]:g} {bg_color[1]:g} {bg_color[2]:g} rg\n".encode("ascii"))
            elif len(bg_color) == 4:
                content_parts.append(f"{bg_color[0]:g} {bg_color[1]:g} {bg_color[2]:g} {bg_color[3]:g} k\n".encode("ascii"))
            # Draw rectangle covering the entire annotation area.
            # PDF 're' requires 4 operands: x y width height
            content_parts.append(
                b"0 0 "
                + format_number(draw_width).encode("ascii")
                + b" "
                + format_number(draw_height).encode("ascii")
                + b" re f\n"
            )

        # Draw the image only if we have a real image
        if has_real_image:
            content_parts.append(
                format_number(draw_width).encode("ascii")
                + b" 0 0 "
                + format_number(draw_height).encode("ascii")
                + b" 0 0 cm /Im0 Do\n"
            )

        # Build resources based on whether we have a real image or not
        if has_real_image:
            resources = engine._build_appearance_resources(
                ext_gstates=ext_gstates,
                fonts={},
                xobjects={"Im0": image_xobject},
            )
        else:
            # Color-only artifact: no image to draw, no image XObject needed
            resources = engine._build_appearance_resources(
                ext_gstates=ext_gstates,
                fonts={},
                xobjects=None,
            )

        content = b"".join(content_parts)

        # Register the appearance stream
        rect = (x0 + margin, y0, x1 - margin, y0 + draw_height)
        try:
            ap_ref = engine._register_annotation_appearance(rect, {"N": content}, resources)
        except Exception as e:
            raise ValueError(f"Failed to create annotation appearance: {e}")

        # Create the annotation dictionary
        annot = PdfDictionary(
            {
                PdfName("Type"): PdfName("Annot"),
                PdfName("Subtype"): PdfName("Artifact"),
                PdfName("Rect"): PdfArray(
                    [PdfNumber(v) for v in rect]
                ),
            }
        )
        annot.mapping[PdfName("AP")] = ap_ref

        # Add background color to annotation dictionary under /C (PDF standard for annotation color)
        if artifact._background_color is not None:
            from aspose_pdf.engine.content_authoring import normalize_color
            bg_color = normalize_color(artifact._background_color)
            color_array = PdfArray([PdfNumber(float(c)) for c in bg_color])
            annot.mapping[PdfName("C")] = color_array

        # Add to page's annotations
        annot_ref = engine._cos_doc.register_object(annot)

        page_id = engine._page_obj_ids[self._page._index]
        if page_id == 0:
            raise ValueError("Invalid page ID")

        page_dict = engine._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            raise ValueError("Page dictionary not found")

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            annots_array = PdfArray([annot_ref])
            page_dict.mapping[PdfName("Annots")] = annots_ref = engine._cos_doc.register_object(annots_array)
        else:
            annots_array = engine._resolve(annots_ref)
            if isinstance(annots_array, PdfArray):
                annots_array.items.append(annot_ref)
            else:
                # Convert to array
                new_array = PdfArray([annots_array, annot_ref])
                engine._cos_doc.objects[annots_ref.object_number] = new_array
                annots_ref = new_array

    def delete(self, index: int) -> None:
        """Remove an artifact from the page.

        Parameters
        ----------
        index : int
            The index of the artifact to remove.

        Raises
        ------
        IndexError
            If index is out of range.
        """
        # Get the annotations array
        document = self._page._document
        document._ensure_not_disposed()
        engine = document._engine_pdf
        if engine is None:
            raise ValueError("Document has no engine")

        page_id = engine._page_obj_ids[self._page._index]
        if page_id == 0:
            raise ValueError("Invalid page ID")

        page_dict = engine._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            raise ValueError("Page dictionary not found")

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            raise IndexError("Page has no annotations")

        annots_array = engine._resolve(annots_ref)
        if not isinstance(annots_array, PdfArray):
            raise IndexError("Annotations array not found")

        # Validate index
        if index < 0:
            index += len(annots_array.items)
        if index < 0 or index >= len(annots_array.items):
            raise IndexError("Artifact index out of range")

        # Remove the annotation
        annots_array.items.pop(index)

        # Update the reference
        engine._cos_doc.objects[annots_ref.object_number] = annots_array

    def __len__(self) -> int:
        """Return the number of artifacts on the page.

        Returns
        -------
        int
            The count of artifact annotations.
        """
        document = self._page._document
        document._ensure_not_disposed()
        engine = document._engine_pdf
        if engine is None:
            return 0

        page_id = engine._page_obj_ids[self._page._index]
        if page_id == 0:
            return 0

        page_dict = engine._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            return 0

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            return 0

        annots_array = engine._resolve(annots_ref)
        if not isinstance(annots_array, PdfArray):
            return 0

        # Count only Artifact subtypes
        count = 0
        for item in annots_array.items:
            annot = engine._resolve(item)
            if isinstance(annot, PdfDictionary):
                subtype = annot.mapping.get(PdfName("Subtype"))
                if subtype is not None:
                    subtype_str = subtype.name.lstrip("/")
                    if subtype_str == "Artifact":
                        count += 1
        return count

    def __iter__(self):
        """Iterate over artifact annotations.

        Yields
        ------
        Artifact
            Each artifact annotation on the page as an Artifact instance.
        """
        from aspose_pdf.annotations import Annotation

        document = self._page._document
        document._ensure_not_disposed()
        engine = document._engine_pdf
        if engine is None:
            return

        page_id = engine._page_obj_ids[self._page._index]
        if page_id == 0:
            return

        page_dict = engine._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            return

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            return

        annots_array = engine._resolve(annots_ref)
        if not isinstance(annots_array, PdfArray):
            return

        for i, item in enumerate(annots_array.items):
            annot = engine._resolve(item)
            if isinstance(annot, PdfDictionary):
                subtype = annot.mapping.get(PdfName("Subtype"))
                if subtype is not None:
                    subtype_str = subtype.name.lstrip("/")
                    if subtype_str == "Artifact":
                        # Get the annotation data
                        data = engine.get_annotation(self._page._index, i)
                        if data is not None and data.get("Subtype") == "Artifact":
                            # Wrap in Artifact class
                            yield Artifact._from_annotation(Annotation(self._page, i, data))

    def __getitem__(self, index: int):
        """Get an artifact by index.

        Parameters
        ----------
        index : int
            The index of the artifact to retrieve.

        Returns
        -------
        Artifact
            The artifact annotation at the given index.

        Raises
        ------
        IndexError
            If index is out of range.
        """
        from aspose_pdf.annotations import Annotation

        document = self._page._document
        document._ensure_not_disposed()
        engine = document._engine_pdf
        if engine is None:
            raise IndexError("Document has no engine")

        page_id = engine._page_obj_ids[self._page._index]
        if page_id == 0:
            raise IndexError("Invalid page ID")

        page_dict = engine._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            raise IndexError("Page dictionary not found")

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            raise IndexError("Page has no annotations")

        annots_array = engine._resolve(annots_ref)
        if not isinstance(annots_array, PdfArray):
            raise IndexError("Annotations array not found")

        # Handle negative indices
        if index < 0:
            index += len(annots_array.items)
        if index < 0 or index >= len(annots_array.items):
            raise IndexError("Artifact index out of range")

        # Find the artifact at this index (skipping non-Artifact annotations)
        artifact_index = 0
        for i, item in enumerate(annots_array.items):
            annot = engine._resolve(item)
            if isinstance(annot, PdfDictionary):
                subtype = annot.mapping.get(PdfName("Subtype"))
                if subtype is not None:
                    subtype_str = subtype.name.lstrip("/")
                    if subtype_str == "Artifact":
                        if artifact_index == index:
                            data = engine.get_annotation(self._page._index, i)
                            if data is not None and data.get("Subtype") == "Artifact":
                                annotation = Annotation(self._page, i, data)
                                return Artifact._from_annotation(annotation)
                        artifact_index += 1

        raise IndexError("Artifact index out of range")
