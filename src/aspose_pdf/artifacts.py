"""Background artifacts: images that appear on page backgrounds.

This module provides the BackgroundArtifact class for adding background images
to PDF pages, and the ArtifactCollection class for managing artifacts on a page.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from aspose_pdf.pages import Page

from aspose_pdf.engine.cos import PdfArray, PdfDictionary, PdfName, PdfNumber

__all__ = ["ArtifactCollection", "BackgroundArtifact"]


class BackgroundArtifact:
    """A background image that can be added to a page.

    A BackgroundArtifact represents an image that will be drawn as the
    background of a page when appended to the page's artifacts collection.

    Constructors
    ----------
    BackgroundArtifact()
        Creates a new BackgroundArtifact with no image set.
    """

    __slots__ = ("_image_data", "_image_path")

    def __init__(self) -> None:
        """Create a new BackgroundArtifact with no image.

        The background_image property must be set before appending the artifact
        to a page's artifacts collection.
        """
        self._image_data: bytes | None = None
        self._image_path: str | None = None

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
        - Any object with a read() method (e.g., FileIO from .NET API)

        Parameters
        ----------
        value : bytes, str, Path, io.BytesIO, or file-like object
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
            # Support file-like objects (e.g., FileIO from .NET API)
            self._image_data = value.read()
            self._image_path = None
        else:
            raise TypeError(
                f"background_image must be bytes, str, Path, or BytesIO, "
                f"got {type(value).__name__}"
            )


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
        annotation's rectangle.

        Parameters
        ----------
        artifact : BackgroundArtifact
            The artifact to add. Must have background_image set.

        Raises
        ------
        TypeError
            If artifact is not a BackgroundArtifact.
        ValueError
            If artifact.background_image is None (no image set).
        """
        if not isinstance(artifact, BackgroundArtifact):
            raise TypeError(
                f"append() expects BackgroundArtifact, got {type(artifact).__name__}"
            )

        # Read the image data
        image_data = artifact._image_data
        image_path = artifact._image_path

        if image_data is None and image_path is None:
            raise ValueError(
                "BackgroundArtifact.background_image must be set before appending"
            )

        # Read from file if path is set
        if image_data is None and image_path is not None:
            image_data = Path(image_path).read_bytes()

        assert image_data is not None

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
        x0, y0, x1, _y1 = page_rect

        # Read the image to get its dimensions
        try:
            from aspose_pdf.engine.simple_pdf import prepare_image
            prepared = prepare_image(image_data, limits=engine._load_limits, budget=engine._load_budget)
        except Exception:
            raise ValueError("Failed to prepare image data")

        # Calculate scaled dimensions (fit to page width)
        img_width = float(prepared.width)
        img_height = float(prepared.height)

        # Scale to fit page width with some margin
        margin = 0.0
        target_width = x1 - x0 - margin * 2
        if img_width > 0:
            scale = target_width / img_width
            draw_width = target_width
            draw_height = img_height * scale
        else:
            draw_width = 100
            draw_height = 100

        # Create image XObject
        image_xobject = engine._register_image_xobject(prepared)

        # Build the appearance stream content: draw the image
        # Image is drawn at (0,0) with width and height
        from aspose_pdf.engine.content_authoring import format_number
        content = (
            format_number(draw_width).encode("ascii")
            + b" 0 0 "
            + format_number(draw_height).encode("ascii")
            + b" 0 0 cm /Im0 Do\n"
        )

        # Build resources with the image XObject
        resources = engine._build_appearance_resources(
            ext_gstates={},
            fonts={},
            xobjects={"Im0": image_xobject},
        )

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
        Annotation
            Each artifact annotation on the page.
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
                            yield Annotation(self._page, i, data)

    def __getitem__(self, index: int):
        """Get an artifact by index.

        Parameters
        ----------
        index : int
            The index of the artifact to retrieve.

        Returns
        -------
        Annotation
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
                                return Annotation(self._page, i, data)
                        artifact_index += 1

        raise IndexError("Artifact index out of range")
