"""Tests for DefaultAppearance class and Color.to_rgb() method."""

import pytest

from aspose_pdf.annotations import DefaultAppearance
from aspose_pdf.color import Color
from aspose_pdf.exceptions import PdfValidationException
from aspose_pdf.font_registry import FontDescriptor


class TestDefaultAppearance:
    """Tests for DefaultAppearance class."""

    def test_default_constructor(self):
        """Default constructor creates instance with None values."""
        da = DefaultAppearance()
        assert da.font_name is None
        assert da.font_size is None
        assert da.text_color is None

    def test_constructor_with_font_name(self):
        """Constructor accepts font name string, font size, and text color."""
        da = DefaultAppearance("Helv", 12, Color.black.to_rgb())
        assert da.font_name == "Helv"
        assert da.font_size == 12.0
        assert da.text_color == (0.0, 0.0, 0.0)

    def test_constructor_with_font_descriptor(self):
        """Constructor accepts FontDescriptor, font size, and text color."""
        font = FontDescriptor("Arial", "Standard")
        da = DefaultAppearance(font, 10, Color.red.to_rgb())
        assert da.font_name == "Arial"
        assert da.font_size == 10.0
        assert da.text_color == (1.0, 0.0, 0.0)

    def test_constructor_font_size_validation(self):
        """font_size must be a number."""
        font = FontDescriptor("Arial", "Standard")
        with pytest.raises(TypeError, match="font_size must be a number"):
            DefaultAppearance(font, "12", Color.black.to_rgb())
        with pytest.raises(TypeError, match="font_size must be a number"):
            DefaultAppearance(font, True, Color.black.to_rgb())

    def test_constructor_font_type_validation(self):
        """font must be a string or FontDescriptor."""
        with pytest.raises(TypeError, match="font must be a string or FontDescriptor"):
            DefaultAppearance(123, 10, Color.black.to_rgb())
        # None is allowed as first arg to create default instance
        da = DefaultAppearance(None, 10, Color.black.to_rgb())
        assert da.font_name is None
        assert da.font_size is None
        assert da.text_color is None

    def test_constructor_rejects_mock_font_like(self):
        """Constructor rejects objects with name/font_type but not FontDescriptor."""
        class MockFontLike:
            name = "InvalidFont"
            font_type = "Unknown"

        with pytest.raises(TypeError, match="font must be a string or FontDescriptor"):
            DefaultAppearance(MockFontLike(), 10, Color.black.to_rgb())

    def test_font_name_getter_setter(self):
        """font_name getter and setter work correctly."""
        da = DefaultAppearance()
        da.font_name = "Helv"
        assert da.font_name == "Helv"
        da.font_name = None
        assert da.font_name is None

    def test_font_name_setter_validation(self):
        """font_name setter rejects non-string values."""
        da = DefaultAppearance()
        with pytest.raises(TypeError, match="font_name must be a string or None"):
            da.font_name = 123

    def test_font_size_getter_setter(self):
        """font_size getter and setter work correctly."""
        da = DefaultAppearance()
        da.font_size = 12.5
        assert da.font_size == 12.5
        da.font_size = None
        assert da.font_size is None

    def test_font_size_setter_validation(self):
        """font_size setter rejects non-number values."""
        da = DefaultAppearance()
        with pytest.raises(TypeError, match="font_size must be a number"):
            da.font_size = "12"
        with pytest.raises(TypeError, match="font_size must be a number"):
            da.font_size = True

    def test_text_color_getter_setter(self):
        """text_color getter and setter work correctly."""
        da = DefaultAppearance()
        color = Color.rgb(1.0, 0.0, 0.0)
        da.text_color = color
        assert da.text_color is color
        da.text_color = (0.5, 0.5, 0.5)
        assert da.text_color == (0.5, 0.5, 0.5)
        da.text_color = None
        assert da.text_color is None


class TestColorToRgb:
    """Tests for Color.to_rgb() method."""

    def test_rgb_color_to_rgb(self):
        """to_rgb() returns RGB components directly."""
        c = Color.rgb(1.0, 0.5, 0.25)
        rgb = c.to_rgb()
        assert rgb == (1.0, 0.5, 0.25)

    def test_gray_color_to_rgb(self):
        """to_rgb() replicates gray level for RGB."""
        c = Color.gray(0.5)
        rgb = c.to_rgb()
        assert rgb == (0.5, 0.5, 0.5)

    def test_black_to_rgb(self):
        """Color.black.to_rgb() returns (0, 0, 0)."""
        rgb = Color.black.to_rgb()
        assert rgb == (0.0, 0.0, 0.0)

    def test_red_to_rgb(self):
        """Color.red.to_rgb() returns (1, 0, 0)."""
        rgb = Color.red.to_rgb()
        assert rgb == (1.0, 0.0, 0.0)

    def test_green_to_rgb(self):
        """Color.green.to_rgb() returns green RGB components."""
        rgb = Color.green.to_rgb()
        # green is defined as #FF008000 in ARGB hex, which is RGB(0, 128, 0) = (0, 0.5, 0)
        assert rgb == (0.0, 0.5019607843137255, 0.0)

    def test_blue_to_rgb(self):
        """Color.blue.to_rgb() returns (0, 0, 1)."""
        rgb = Color.blue.to_rgb()
        assert rgb == (0.0, 0.0, 1.0)

    def test_cmyk_to_rgb(self):
        """to_rgb() converts CMYK to RGB."""
        c = Color.cmyk(0.0, 0.0, 0.0, 1.0)  # Black in CMYK
        rgb = c.to_rgb()
        assert rgb == (0.0, 0.0, 0.0)

    def test_gradient_to_rgb_raises(self):
        """to_rgb() raises PdfValidationException for gradient colors."""
        from aspose_pdf.color import GradientAxialShading, Point

        start = Color.black
        end = Color.white
        gradient = GradientAxialShading(start, end, Point(0, 0), Point(1, 1))
        c = Color(gradient, 0.0, 0.0, 0.0)
        with pytest.raises(PdfValidationException, match=r"gradient.*RGB"):
            c.to_rgb()
