"""Tests for 3D annotation support in aspose_pdf.annotations."""



class TestPDF3DContent:
    """Tests for PDF3DContent class."""

    def test_import_from_annotations(self):
        """Test that PDF3DContent can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import PDF3DContent

        assert PDF3DContent is not None

    def test_import_from_annotations_pdf3d(self):
        """Test that PDF3DContent can be imported from aspose_pdf.annotations.pdf3d."""
        from aspose_pdf.annotations.pdf3d import PDF3DContent

        assert PDF3DContent is not None

    def test_same_object(self):
        """Test that both imports refer to the same class object."""
        from aspose_pdf.annotations import PDF3DContent as ann_pdf3d_content
        from aspose_pdf.annotations.pdf3d import PDF3DContent as pdf3d_pdf3d_content

        assert ann_pdf3d_content is pdf3d_pdf3d_content

    def test_in_all(self):
        """Test that PDF3DContent is listed in __all__."""
        from aspose_pdf import annotations

        assert "PDF3DContent" in annotations.__all__

    def test_constructor_with_filename(self):
        """Test creating PDF3DContent with a filename."""
        from aspose_pdf.annotations import PDF3DContent

        content = PDF3DContent("test.u3d")

        assert content.content_path == "test.u3d"


class TestPDF3DArtwork:
    """Tests for PDF3DArtwork class."""

    def test_import_from_annotations(self):
        """Test that PDF3DArtwork can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import PDF3DArtwork

        assert PDF3DArtwork is not None

    def test_same_object(self):
        """Test that both imports refer to the same class object."""
        from aspose_pdf.annotations import PDF3DArtwork as ann_pdf3d_artwork
        from aspose_pdf.annotations.pdf3d import PDF3DArtwork as pdf3d_pdf3d_artwork

        assert ann_pdf3d_artwork is pdf3d_pdf3d_artwork

    def test_in_all(self):
        """Test that PDF3DArtwork is listed in __all__."""
        from aspose_pdf import annotations

        assert "PDF3DArtwork" in annotations.__all__


class TestPDF3DView:
    """Tests for PDF3DView class."""

    def test_import_from_annotations(self):
        """Test that PDF3DView can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import PDF3DView

        assert PDF3DView is not None

    def test_same_object(self):
        """Test that both imports refer to the same class object."""
        from aspose_pdf.annotations import PDF3DView as ann_pdf3d_view
        from aspose_pdf.annotations.pdf3d import PDF3DView as pdf3d_pdf3d_view

        assert ann_pdf3d_view is pdf3d_pdf3d_view

    def test_in_all(self):
        """Test that PDF3DView is listed in __all__."""
        from aspose_pdf import annotations

        assert "PDF3DView" in annotations.__all__


class TestPDF3DLightingScheme:
    """Tests for PDF3DLightingScheme enum."""

    def test_import_from_annotations(self):
        """Test that PDF3DLightingScheme can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import PDF3DLightingScheme

        assert PDF3DLightingScheme is not None

    def test_same_object(self):
        """Test that both imports refer to the same enum class."""
        from aspose_pdf.annotations import PDF3DLightingScheme as ann_lighting
        from aspose_pdf.annotations.pdf3d import PDF3DLightingScheme as pdf3d_lighting

        assert ann_lighting is pdf3d_lighting

    def test_in_all(self):
        """Test that PDF3DLightingScheme is listed in __all__."""
        from aspose_pdf import annotations

        assert "PDF3DLightingScheme" in annotations.__all__

    def test_has_expected_values(self):
        """Test that PDF3DLightingScheme has expected enum values."""
        from aspose_pdf.annotations import PDF3DLightingScheme

        assert hasattr(PDF3DLightingScheme, "HEADLAMP")
        assert hasattr(PDF3DLightingScheme, "WHITE")
        assert hasattr(PDF3DLightingScheme, "GRAY")
        assert hasattr(PDF3DLightingScheme, "DARK")
        assert hasattr(PDF3DLightingScheme, "CUSTOM")


class TestPDF3DRenderMode:
    """Tests for PDF3DRenderMode enum."""

    def test_import_from_annotations(self):
        """Test that PDF3DRenderMode can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import PDF3DRenderMode

        assert PDF3DRenderMode is not None

    def test_same_object(self):
        """Test that both imports refer to the same enum class."""
        from aspose_pdf.annotations import PDF3DRenderMode as ann_render_mode
        from aspose_pdf.annotations.pdf3d import PDF3DRenderMode as pdf3d_render_mode

        assert ann_render_mode is pdf3d_render_mode

    def test_in_all(self):
        """Test that PDF3DRenderMode is listed in __all__."""
        from aspose_pdf import annotations

        assert "PDF3DRenderMode" in annotations.__all__

    def test_has_expected_values(self):
        """Test that PDF3DRenderMode has expected enum values."""
        from aspose_pdf.annotations import PDF3DRenderMode

        assert hasattr(PDF3DRenderMode, "SOLID")
        assert hasattr(PDF3DRenderMode, "WIREFRAME")
        assert hasattr(PDF3DRenderMode, "TRANSPARENT")
