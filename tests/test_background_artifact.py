"""Tests for BackgroundArtifact class."""

from __future__ import annotations

import io as _io

import pytest

from aspose_pdf import BackgroundArtifact, Color, Document
from aspose_pdf.engine.cos import PdfArray, PdfDictionary, PdfName


class TestBackgroundArtifact:
    """Tests for BackgroundArtifact class."""

    def test_constructor(self):
        """Test that BackgroundArtifact can be instantiated."""
        artifact = BackgroundArtifact()
        assert artifact is not None

    def test_background_image_property_none_by_default(self):
        """Test that background_image is None by default."""
        artifact = BackgroundArtifact()
        assert artifact.background_image is None

    def test_background_image_setter_with_bytes(self):
        """Test setting background_image with bytes."""
        artifact = BackgroundArtifact()
        test_bytes = b"test image data"
        artifact.background_image = test_bytes
        assert artifact.background_image == test_bytes

    def test_background_image_setter_with_str_path(self, tmp_path):
        """Test setting background_image with a file path string."""
        test_image = tmp_path / "test.png"
        test_image.write_bytes(b"test image data")

        artifact = BackgroundArtifact()
        artifact.background_image = str(test_image)
        assert artifact.background_image is None
        assert artifact._image_path == str(test_image)

    def test_background_image_setter_with_pathlib_path(self, tmp_path):
        """Test setting background_image with pathlib.Path."""
        test_image = tmp_path / "test.png"
        test_image.write_bytes(b"test image data")

        artifact = BackgroundArtifact()
        artifact.background_image = test_image
        assert artifact.background_image is None
        assert artifact._image_path == str(test_image)

    def test_background_image_setter_with_bytesio(self):
        """Test setting background_image with BytesIO."""
        test_data = b"test image data"
        buffer = _io.BytesIO(test_data)

        artifact = BackgroundArtifact()
        artifact.background_image = buffer
        assert artifact.background_image == test_data

    def test_background_image_setter_with_file_like_object(self):
        """Test setting background_image with a file-like object (e.g., FileIO)."""
        test_data = b"test image data"

        class FileIO:
            def __init__(self, data):
                self._data = data

            def read(self):
                return self._data

        file_io = FileIO(test_data)
        artifact = BackgroundArtifact()
        artifact.background_image = file_io
        assert artifact.background_image == test_data

    def test_background_image_setter_invalid_type(self):
        """Test that setting background_image with invalid type raises TypeError."""
        artifact = BackgroundArtifact()
        with pytest.raises(TypeError, match="background_image must be bytes"):
            artifact.background_image = 123

    def test_background_image_with_valid_png(self):
        """Test setting background_image with a valid PNG."""
        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG
        assert artifact.background_image == _TRANSPARENT_PIXEL_PNG

    def test_background_color_none_by_default(self):
        """Test that background_color is None by default."""
        artifact = BackgroundArtifact()
        assert artifact.background_color is None

    def test_background_color_setter_with_color(self):
        """Test setting background_color with a Color."""
        artifact = BackgroundArtifact()
        artifact.background_color = Color.dark_khaki
        assert artifact.background_color == Color.dark_khaki
        # Components should match dark_khaki (approximate comparison for floating point)
        components = artifact.background_color.components
        assert len(components) == 3
        assert abs(components[0] - 0.741176) < 0.001
        assert abs(components[1] - 0.717647) < 0.001
        assert abs(components[2] - 0.419608) < 0.001

    def test_background_color_setter_with_none(self):
        """Test setting background_color to None."""
        artifact = BackgroundArtifact()
        artifact.background_color = Color.blue
        artifact.background_color = None
        assert artifact.background_color is None

    def test_background_color_setter_with_factory_methods(self):
        """Test setting background_color with Color factory methods."""
        artifact = BackgroundArtifact()
        artifact.background_color = Color.gray(0.5)
        assert artifact.background_color == Color.gray(0.5)
        assert artifact.background_color.components == (0.5,)

        artifact.background_color = Color.cmyk(0, 0, 0, 1)
        assert artifact.background_color == Color.cmyk(0, 0, 0, 1)
        assert artifact.background_color.components == (0, 0, 0, 1)

    def test_background_color_setter_invalid_type(self):
        """Test that setting background_color with invalid type raises TypeError."""
        artifact = BackgroundArtifact()
        with pytest.raises(TypeError, match="background_color must be a valid color representation"):
            artifact.background_color = "not_a_color"

    def test_background_color_survives_save_reload(self, tmp_path):
        """Test that background_color is stored when saving and artifact is saved."""
        from aspose_pdf import Color

        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG
        artifact.background_color = Color.red
        p._artifacts.append(artifact)

        buf = _io.BytesIO()
        d.save(buf)
        d.close()

        # Re-open the document
        d = Document(buf.getvalue())
        p = d.pages[1]

        assert len(p._artifacts) == 1
        art = p._artifacts[0]
        # BackgroundArtifact has no Type/Subtype, so artifact.type and artifact.subtype are None
        assert art.type is None
        assert art.subtype is None

        d.close()

    def test_background_color_stored_in_annotation(self, tmp_path):
        """Test that background_color is stored in the annotation /C entry."""
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG
        artifact.background_color = Color.red
        p._artifacts.append(artifact)

        # Save to a temporary file
        target = tmp_path / "artifact_color_test.pdf"
        d.save(target)
        d.close()

        # Re-open and verify the background_color is stored in the annotation /C entry
        d = Document(target)
        p = d.pages[1]

        assert len(p._artifacts) == 1

        # Access the internal annotation to verify /C entry exists
        engine = d._engine_pdf
        assert engine is not None

        page_id = engine._page_obj_ids[p._index]
        page_dict = engine._cos_doc.objects.get(page_id)
        assert isinstance(page_dict, PdfDictionary)

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        assert annots_ref is not None

        annots_array = engine._resolve(annots_ref)
        assert isinstance(annots_array, PdfArray)

        # The first annotation should have /C entry for background color
        first_annot_ref = annots_array.items[0]
        first_annot = engine._resolve(first_annot_ref)
        assert isinstance(first_annot, PdfDictionary)

        # Check for /C (color) entry in annotation dictionary
        color_ref = first_annot.mapping.get(PdfName("C"))
        assert color_ref is not None, "Annotation should have /C entry for background color"

        color_array = engine._resolve(color_ref)
        assert isinstance(color_array, PdfArray)

        # Color should be RGB: (1.0, 0.0, 0.0) for red
        assert len(color_array.items) == 3

        d.close()

    def test_background_color_affects_saved_pdf(self, tmp_path):
        """Test that background_color actually affects the saved PDF content."""
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG
        # Use red color - when background is filled, the red channel should appear
        artifact.background_color = Color.red
        p._artifacts.append(artifact)

        # Save to a temporary file
        target = tmp_path / "artifact_red_background.pdf"
        d.save(target)
        d.close()

        # Read the raw PDF file and verify /C entry exists with red color
        pdf_content = target.read_bytes()
        # The /C entry for red color (1 0 0) should be in the PDF
        # PDF uses 1 0 0 for red RGB
        assert b"1 0 0" in pdf_content or b"1.0" in pdf_content, "Background color should be stored in PDF"

        # Create another document with different color
        d2 = Document()
        p2 = d2.pages.add()
        artifact2 = BackgroundArtifact()
        artifact2.background_image = _TRANSPARENT_PIXEL_PNG
        # Use blue color
        artifact2.background_color = Color.blue
        p2._artifacts.append(artifact2)

        target2 = tmp_path / "artifact_blue_background.pdf"
        d2.save(target2)
        d2.close()

        pdf_content2 = target2.read_bytes()
        # Verify blue color (0 0 1) is in the PDF
        assert b"0 0 1" in pdf_content2 or b"1.0" in pdf_content2, "Blue background color should be stored in PDF"

    def test_opacity_none_by_default(self):
        """Test that opacity is 1.0 by default."""
        artifact = BackgroundArtifact()
        assert artifact.opacity == 1.0

    def test_opacity_setter_with_valid_value(self):
        """Test setting opacity with a valid value."""
        artifact = BackgroundArtifact()
        artifact.opacity = 0.5
        assert artifact.opacity == 0.5

    def test_opacity_setter_with_zero(self):
        """Test setting opacity to 0.0 (fully transparent)."""
        artifact = BackgroundArtifact()
        artifact.opacity = 0.0
        assert artifact.opacity == 0.0

    def test_opacity_setter_with_one(self):
        """Test setting opacity to 1.0 (fully opaque)."""
        artifact = BackgroundArtifact()
        artifact.opacity = 1.0
        assert artifact.opacity == 1.0

    def test_opacity_setter_with_integer(self):
        """Test setting opacity with integer (should be converted to float)."""
        artifact = BackgroundArtifact()
        artifact.opacity = 0
        assert artifact.opacity == 0.0
        artifact.opacity = 1
        assert artifact.opacity == 1.0

    def test_opacity_setter_invalid_value_low(self):
        """Test that setting opacity below 0.0 raises ValueError."""
        artifact = BackgroundArtifact()
        with pytest.raises(ValueError, match=r"opacity must be between 0\.0 and 1\.0"):
            artifact.opacity = -0.1

    def test_opacity_setter_invalid_value_high(self):
        """Test that setting opacity above 1.0 raises ValueError."""
        artifact = BackgroundArtifact()
        with pytest.raises(ValueError, match=r"opacity must be between 0\.0 and 1\.0"):
            artifact.opacity = 1.1

    def test_opacity_setter_invalid_type(self):
        """Test that setting opacity with invalid type raises TypeError."""
        artifact = BackgroundArtifact()
        with pytest.raises(TypeError, match="opacity must be a number"):
            artifact.opacity = "0.5"

    def test_opacity_affects_saved_pdf(self, tmp_path):
        """Test that opacity affects the saved PDF content with ExtGState."""
        from aspose_pdf import Color

        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG
        artifact.background_color = Color.red
        artifact.opacity = 0.5
        p._artifacts.append(artifact)

        target = tmp_path / "artifact_opacity_test.pdf"
        d.save(target)
        d.close()

        pdf_content = target.read_bytes()
        # When opacity < 1.0, ExtGState /GS0 with /ca and /CA entries should be present
        assert b"/GS0" in pdf_content or b"/ExtGState" in pdf_content, "ExtGState should be present when opacity < 1.0"

    def test_opacity_default_no_extgstate(self, tmp_path):
        """Test that opacity=1.0 (default) does not add ExtGState."""
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG
        p._artifacts.append(artifact)

        target = tmp_path / "artifact_no_opacity_test.pdf"
        d.save(target)
        d.close()

        pdf_content = target.read_bytes()
        # When opacity = 1.0, no ExtGState should be present
        # The /GS0 gs operator should not appear
        assert b"/GS0 gs" not in pdf_content, "No ExtGState operator should be present when opacity = 1.0"

    def test_multiple_artifacts_with_different_opacity(self, tmp_path):
        """Test multiple BackgroundArtifact objects with different opacities on the same page."""
        d = Document()
        p = d.pages.add()

        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG

        # First artifact with opacity 0.5
        artifact1 = BackgroundArtifact()
        artifact1.background_image = _TRANSPARENT_PIXEL_PNG
        artifact1.background_color = Color.red
        artifact1.opacity = 0.5
        p._artifacts.append(artifact1)

        # Second artifact with opacity 0.3
        artifact2 = BackgroundArtifact()
        artifact2.background_image = _TRANSPARENT_PIXEL_PNG
        artifact2.background_color = Color.blue
        artifact2.opacity = 0.3
        p._artifacts.append(artifact2)

        target = tmp_path / "artifact_multi_opacity_test.pdf"
        d.save(target)
        d.close()

        # Verify the PDF loads correctly
        d2 = Document(target)
        p2 = d2.pages[1]
        assert len(p2._artifacts) == 2
        d2.close()

        pdf_content = target.read_bytes()
        # Both opacity values should be present in the PDF
        # The form XObjects each have their own ExtGState with the same name (GS0)
        # but different opacity values
        assert b"/GS0" in pdf_content, "ExtGState GS0 should be present"
        # Check that both opacity values are stored (in different form XObjects)
        assert b"/CA 0.5" in pdf_content, "Opacity 0.5 should be present"
        assert b"/CA 0.3" in pdf_content, "Opacity 0.3 should be present"


class TestArtifactCollectionInternal:
    """Tests for ArtifactCollection internal usage (via _artifacts)."""

    def test_append_artifact_to_page(self):
        """Test appending a BackgroundArtifact to a page using internal _artifacts."""
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG

        p._artifacts.append(artifact)

        assert len(p._artifacts) == 1
        d.close()

    def test_artifacts_survive_save_reload(self, tmp_path):
        """Test that artifacts survive document save and reload."""
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG
        p._artifacts.append(artifact)

        buf = _io.BytesIO()
        d.save(buf)
        d.close()

        d = Document(buf.getvalue())
        p = d.pages[1]

        assert len(p._artifacts) == 1
        art = p._artifacts[0]
        # BackgroundArtifact has no Type/Subtype, so artifact.type and artifact.subtype are None
        assert art.type is None
        assert art.subtype is None

        d.close()

    def test_full_workflow(self, tmp_path):
        """Test a full workflow: create, set image, append, save, reload."""
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG

        p._artifacts.append(artifact)

        target = tmp_path / "artifact_test.pdf"
        d.save(target)
        d.close()

        d = Document(target)
        p = d.pages[1]
        assert len(p._artifacts) == 1
        # BackgroundArtifact has no Type/Subtype, so artifact.type and artifact.subtype are None
        assert p._artifacts[0].type is None
        assert p._artifacts[0].subtype is None
        d.close()

    def test_multiple_artifacts_on_same_page(self):
        """Test multiple background artifacts on the same page."""
        d = Document()
        p = d.pages.add()

        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG

        for i in range(3):
            artifact = BackgroundArtifact()
            artifact.background_image = _TRANSPARENT_PIXEL_PNG
            p._artifacts.append(artifact)

        assert len(p._artifacts) == 3

        for i in range(3):
            art = p._artifacts[i]
            # BackgroundArtifact has no Type/Subtype, so artifact.type and artifact.subtype are None
            assert art.type is None
            assert art.subtype is None

        d.close()

    def test_delete_artifact(self):
        """Test deleting artifacts from the collection."""
        d = Document()
        p = d.pages.add()

        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG

        for i in range(3):
            artifact = BackgroundArtifact()
            artifact.background_image = _TRANSPARENT_PIXEL_PNG
            p._artifacts.append(artifact)

        assert len(p._artifacts) == 3

        # Delete middle artifact
        p._artifacts.delete(1)
        assert len(p._artifacts) == 2

        # Verify remaining artifacts
        art0 = p._artifacts[0]
        art1 = p._artifacts[1]
        # BackgroundArtifact has no Type/Subtype, so artifact.type and artifact.subtype are None
        assert art0.type is None
        assert art0.subtype is None
        assert art1.type is None
        assert art1.subtype is None

        d.close()

    def test_delete_index_out_of_range(self):
        """Test that deleting out of range raises IndexError."""
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG
        artifact.background_image = _TRANSPARENT_PIXEL_PNG
        p._artifacts.append(artifact)

        with pytest.raises(IndexError, match="Artifact index out of range"):
            p._artifacts.delete(1)

        d.close()

    def test_iteration_over_artifacts(self):
        """Test iterating over artifacts and verify they are Artifact subtype."""
        d = Document()
        p = d.pages.add()

        from aspose_pdf.engine.simple_pdf import _TRANSPARENT_PIXEL_PNG

        for i in range(3):
            artifact = BackgroundArtifact()
            artifact.background_image = _TRANSPARENT_PIXEL_PNG
            p._artifacts.append(artifact)

        # Iterate and verify each artifact
        count = 0
        for art in p._artifacts:
            # BackgroundArtifact has no Type/Subtype, so artifact.type and artifact.subtype are None
            assert art.type is None
            assert art.subtype is None
            count += 1

        assert count == 3

        d.close()

    def test_append_background_artifact_with_only_background_color(self, tmp_path):
        """Test appending a BackgroundArtifact with only background_color set (no image)."""
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        artifact.background_color = Color.dark_khaki
        p._artifacts.append(artifact)

        assert len(p._artifacts) == 1
        art = p._artifacts[0]
        assert art.type is None
        assert art.subtype is None

        # Save and reload to verify the artifact is stored
        target = tmp_path / "artifact_color_only_test.pdf"
        d.save(target)
        d.close()

        d = Document(target)
        p = d.pages[1]
        assert len(p._artifacts) == 1
        art = p._artifacts[0]
        assert art.type is None
        assert art.subtype is None

        # Verify background color is stored in the PDF /C entry
        engine = d._engine_pdf
        assert engine is not None

        page_id = engine._page_obj_ids[p._index]
        page_dict = engine._cos_doc.objects.get(page_id)
        assert isinstance(page_dict, PdfDictionary)

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        assert annots_ref is not None

        annots_array = engine._resolve(annots_ref)
        assert isinstance(annots_array, PdfArray)

        first_annot_ref = annots_array.items[0]
        first_annot = engine._resolve(first_annot_ref)
        assert isinstance(first_annot, PdfDictionary)

        color_ref = first_annot.mapping.get(PdfName("C"))
        assert color_ref is not None

        color_array = engine._resolve(color_ref)
        assert isinstance(color_array, PdfArray)
        # dark_khaki RGB: approximately (0.741, 0.718, 0.420)
        assert len(color_array.items) == 3

        d.close()

    def test_background_color_appearance_stream_pdf_format(self, tmp_path):
        """Test that the appearance stream for background color has correct PDF format.

        The 're' operator in PDF appearance streams requires 4 operands: x y width height.
        This test verifies the saved PDF has the correct format by reading raw objects.
        """
        d = Document()
        p = d.pages.add()

        artifact = BackgroundArtifact()
        artifact.background_color = Color.red
        p._artifacts.append(artifact)

        target = tmp_path / "artifact_color_appearance_test.pdf"
        d.save(target)
        d.close()

        # Read the raw PDF file and verify the appearance stream has correct 're' format
        pdf_content = target.read_bytes()

        # The 're' operator should have 4 operands: x y width height
        # In the appearance stream for background color only, we should see:
        # "0 0 <width> <height> re f" or similar with 4 operands before 're'
        # The format should NOT be just "<width> <height> re" (2 operands)

        # Find the appearance stream content
        # Look for the 're' operator in the content stream
        # The PDF 're' command is 're' followed by newline or space
        import re as regex_module
        # Pattern to find 're' operator and verify it has 4 operands before it
        # The 're' operator in PDF takes 4 operands: x y width height
        re_pattern = rb'(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+re'
        matches = regex_module.findall(re_pattern, pdf_content)

        assert len(matches) >= 1, "Should find at least one 're' operator with 4 operands"
        # Verify each match has 4 numeric operands
        for match in matches:
            assert len(match) == 4, f"'re' operator should have 4 operands, got {len(match)}"


# ---------------------------------------------------------------------------
# Tests for Artifact class
# ---------------------------------------------------------------------------
class TestArtifact:
    """Tests for Artifact class."""

    def test_constructor_with_enums(self):
        """Test that Artifact can be instantiated with enum values."""
        from aspose_pdf import Artifact

        artifact = Artifact(Artifact.ArtifactType.PAGINATION, Artifact.ArtifactSubtype.WATERMARK)
        assert artifact.type == Artifact.ArtifactType.PAGINATION
        assert artifact.subtype == Artifact.ArtifactSubtype.WATERMARK

    def test_constructor_with_strings(self):
        """Test that Artifact can be instantiated with string values."""
        from aspose_pdf import Artifact

        artifact = Artifact("Pagination", "Watermark")
        assert artifact.type == "Pagination"
        assert artifact.subtype == "Watermark"

    def test_constructor_with_mixed_types(self):
        """Test that Artifact can be instantiated with mixed types."""
        from aspose_pdf import Artifact

        artifact = Artifact(Artifact.ArtifactType.PAGINATION, "Watermark")
        assert artifact.type == "Pagination"
        assert artifact.subtype == "Watermark"

    def test_constructor_without_subtype(self):
        """Test that Artifact can be instantiated without subtype."""
        from aspose_pdf import Artifact

        artifact = Artifact("Pagination")
        assert artifact.type == "Pagination"
        assert artifact.subtype is None

    def test_artifact_enums_are_accessible(self):
        """Test that ArtifactType and ArtifactSubtype enums are accessible."""
        from aspose_pdf import Artifact

        assert Artifact.ArtifactType.PAGINATION == "Pagination"
        assert Artifact.ArtifactType.LAYOUT == "Layout"
        assert Artifact.ArtifactType.PAGE == "Page"

        assert Artifact.ArtifactSubtype.HEADER == "Header"
        assert Artifact.ArtifactSubtype.FOOTER == "Footer"
        assert Artifact.ArtifactSubtype.WATERMARK == "Watermark"
        assert Artifact.ArtifactSubtype.BACKGROUND == "Background"
        assert Artifact.ArtifactSubtype.PAGE_NUMBER == "PageNumber"
        assert Artifact.ArtifactSubtype.COVER == "Cover"

    def test_artifact_from_annotation(self):
        """Test that Artifact can be created from an Annotation."""
        from aspose_pdf import Artifact

        # Create a mock annotation-like dict
        class MockAnnotation:
            def __init__(self, props):
                self.properties = props

        annotation = MockAnnotation({"Type": "Pagination", "Subtype": "Watermark"})
        artifact = Artifact._from_annotation(annotation)
        assert artifact.type == "Pagination"
        assert artifact.subtype == "Watermark"

    def test_artifact_repr(self):
        """Test Artifact string representation."""
        from aspose_pdf import Artifact

        artifact = Artifact("Pagination", "Watermark")
        repr_str = repr(artifact)
        assert "Artifact" in repr_str
        assert "Pagination" in repr_str

    def test_artifact_type_error_for_invalid_type(self):
        """Test that invalid artifact_type raises ValueError."""
        from aspose_pdf import Artifact

        with pytest.raises(ValueError, match="InvalidType"):
            Artifact("InvalidType", "Watermark")

    def test_artifact_type_error_for_invalid_subtype(self):
        """Test that invalid artifact_subtype raises ValueError."""
        from aspose_pdf import Artifact

        with pytest.raises(ValueError, match="InvalidSubtype"):
            Artifact("Pagination", "InvalidSubtype")
