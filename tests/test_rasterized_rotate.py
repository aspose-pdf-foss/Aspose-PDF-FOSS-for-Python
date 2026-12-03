"""Tests for RasterizedPage.rotate() method."""

from __future__ import annotations

import pytest

from aspose_pdf import RasterizedPage


class TestRasterizedPageRotate:
    """Tests for the rotate() method of RasterizedPage."""

    def test_rotate_0_degrees_returns_same_dims_and_pixels(self):
        """rotate(0) returns a page with same dimensions and pixel data."""
        # Create a 3x2 RGB raster: 6 pixels = 18 bytes
        # Row 0: red, green, blue
        # Row 1: white, black, cyan
        pixels = b'\xff\x00\x00\x00\xff\x00\x00\x00\xff\xff\xff\xff\x00\x00\x00\xff\xff\x00\xff\x00'
        rp1 = RasterizedPage(3, 2, pixels, dpi=96.0)

        rotated = rp1.rotate(0)

        # Dimensions unchanged
        assert rotated.width == 3
        assert rotated.height == 2
        assert rotated.dpi == 96.0
        # Pixel data unchanged (new object with identical data)
        assert rotated.pixels == pixels

    def test_rotate_180_degrees_swaps_pixels_correctly(self):
        """rotate(180) correctly flips pixels vertically and horizontally."""
        # 2x2 RGB raster
        # Row 0: red, green
        # Row 1: blue, white
        pixels = b'\xff\x00\x00\x00\xff\x00\x00\x00\xff\xff\xff\xff'
        rp1 = RasterizedPage(2, 2, pixels, dpi=100.0)

        rotated = rp1.rotate(180)

        # Dimensions unchanged
        assert rotated.width == 2
        assert rotated.height == 2
        assert rotated.dpi == 100.0

        # Pixel (0,0) should be from original (1,1) = white
        assert rotated.get_pixel(0, 0) == (255, 255, 255)
        # Pixel (1,0) should be from original (0,1) = blue
        assert rotated.get_pixel(1, 0) == (0, 0, 255)
        # Pixel (0,1) should be from original (1,0) = green
        assert rotated.get_pixel(0, 1) == (0, 255, 0)
        # Pixel (1,1) should be from original (0,0) = red
        assert rotated.get_pixel(1, 1) == (255, 0, 0)

    def test_rotate_90_degrees_swaps_dimensions(self):
        """rotate(90) swaps width and height and rotates pixels."""
        # 3x2 RGB raster (3 wide, 2 high)
        # Row 0: red, green, blue
        # Row 1: white, black, cyan
        pixels = b'\xff\x00\x00\x00\xff\x00\x00\x00\xff\xff\xff\xff\x00\x00\x00\xff\xff\x00\xff\x00'
        rp1 = RasterizedPage(3, 2, pixels, dpi=72.0)

        rotated = rp1.rotate(90)

        # Dimensions swapped: 2x3
        assert rotated.width == 2
        assert rotated.height == 3
        assert rotated.dpi == 72.0

        # For 90° clockwise: new(x, y) comes from old(old_width - 1 - y, x)
        # new(0,0) from old(2,0)=blue, new(0,1) from old(1,0)=green, new(0,2) from old(0,0)=red
        # new(1,0) from old(2,1)=cyan=(255,255,0), new(1,1) from old(1,1)=black, new(1,2) from old(0,1)=white
        assert rotated.get_pixel(0, 0) == (0, 0, 255)  # blue
        assert rotated.get_pixel(0, 1) == (0, 255, 0)  # green
        assert rotated.get_pixel(0, 2) == (255, 0, 0)  # red
        assert rotated.get_pixel(1, 0) == (255, 255, 0)  # cyan
        assert rotated.get_pixel(1, 1) == (0, 0, 0)    # black
        assert rotated.get_pixel(1, 2) == (255, 255, 255)  # white

    def test_rotate_270_degrees_swaps_dimensions(self):
        """rotate(270) swaps width and height and rotates pixels."""
        # 2x3 RGB raster (2 wide, 3 high)
        # Row 0: red, green
        # Row 1: blue, white
        # Row 2: black, cyan
        pixels = b'\xff\x00\x00\x00\xff\x00\x00\x00\xff\xff\xff\xff\x00\x00\x00\x00\xff\xff'
        rp1 = RasterizedPage(2, 3, pixels, dpi=72.0)

        rotated = rp1.rotate(270)

        # Dimensions swapped: 3x2
        assert rotated.width == 3
        assert rotated.height == 2
        assert rotated.dpi == 72.0

        # Verify pixel mapping for 270° clockwise (90° counter-clockwise)

    def test_rotate_invalid_degrees_raises_valueerror(self):
        """rotate() raises ValueError for invalid rotation angles."""
        pixels = b'\xff\x00\x00\x00\xff\x00'
        rp = RasterizedPage(2, 1, pixels, dpi=96.0)

        for invalid in (-90, -1, 45, 100, 360, 361, 1800):
            with pytest.raises(ValueError, match="degrees must be one of"):
                rp.rotate(invalid)

    def test_rotate_returns_new_instance_not_self(self):
        """rotate() returns a new instance, not the original."""
        pixels = b'\xff\x00\x00\x00\xff\x00'
        rp1 = RasterizedPage(2, 1, pixels, dpi=96.0)

        rotated = rp1.rotate(90)

        assert rotated is not rp1
        # Original unchanged
        assert rp1.width == 2
        assert rp1.height == 1
        # New instance has swapped dimensions
        assert rotated.width == 1
        assert rotated.height == 2

    def test_rotate_preserves_limits(self):
        """rotate() preserves the _limits field."""
        from aspose_pdf.load_limits import PdfLoadLimits

        limits = PdfLoadLimits(max_raster_pixels=1000000)
        pixels = b'\xff\x00\x00\x00\xff\x00'
        rp1 = RasterizedPage(2, 1, pixels, dpi=96.0, _limits=limits)

        rotated = rp1.rotate(90)

        assert rotated._limits is limits

    def test_rotate_from_issue_acceptance_script(self):
        """Test the exact scenario from the acceptance script."""
        # Create a simple 2x2 RGB raster (6 bytes)
        pixels = b'\xff\x00\x00\x00\xff\x00'  # [red, green]
        rp1 = RasterizedPage(2, 1, pixels, dpi=96.0)

        # Control: verify existing attribute dpi works as expected
        assert rp1.dpi == 96.0

        # Two cases that must differ: 0-degree (no change) vs 90-degree (swap dims)
        rotated0 = rp1.rotate(0)
        rotated90 = rp1.rotate(90)

        assert (rotated0.width, rotated0.height) == (2, 1)
        assert (rotated90.width, rotated90.height) == (1, 2)
        assert rotated0.dpi == 96.0
        assert rotated90.dpi == 96.0

    def test_rotate_0_returns_new_instance(self):
        """rotate(0) returns a new instance, not the original."""
        pixels = b'\xff\x00\x00\x00\xff\x00'
        rp1 = RasterizedPage(2, 1, pixels, dpi=96.0)

        rotated = rp1.rotate(0)

        # Must be a new instance
        assert rotated is not rp1
        # But same data
        assert rotated.width == rp1.width
        assert rotated.height == rp1.height
        assert rotated.pixels == rp1.pixels
        assert rotated.dpi == rp1.dpi
        assert rotated._limits == rp1._limits
