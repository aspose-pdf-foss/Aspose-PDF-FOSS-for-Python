"""Tests for BackgroundArtifact class."""

from __future__ import annotations

import io as _io

import pytest

from aspose_pdf import BackgroundArtifact, Document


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
