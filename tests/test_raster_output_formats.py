"""Output formats for a rendered page: PNG, TIFF and JPEG, colour and grey.

A rendered page used to be encodable only as PNG or as an *uncompressed* RGB
TIFF, which for a 300 dpi A4 page is tens of megabytes. These tests pin the
compressed, multi-page and greyscale/bilevel forms, and read the encoded bytes
back through the file format rather than through the encoder that wrote them.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

from aspose_pdf import Document
from aspose_pdf.engine.dct import decode as decode_jpeg
from aspose_pdf.engine.image_export import PNG_MAGIC, TiffPage, write_tiff
from aspose_pdf.engine.rasterizer import RasterizedPage
from aspose_pdf.exceptions import PdfValidationException


@pytest.fixture
def pillow():
    """Require Pillow for WebP tests; skip if not available."""
    pillow = pytest.importorskip("PIL.Image")
    features = pytest.importorskip("PIL.features")
    if not features.check("webp"):
        pytest.skip("Pillow was built without WebP")
    return pillow


def _page_raster(dpi: float = 72.0, *, width: int = 64, height: int = 48):
    """A small synthetic raster: a black bar on white, at *dpi*.

    Encoder behaviour does not depend on how the pixels were produced, and a
    real page render at a useful resolution costs seconds; the one test that
    needs a genuinely rendered page renders a page.
    """
    pixels = bytearray(b"\xff" * (width * height * 3))
    for y in range(height // 3, 2 * height // 3):
        start = (y * width + width // 4) * 3
        end = (y * width + 3 * width // 4) * 3
        pixels[start:end] = b"\x00" * (end - start)
    return RasterizedPage(
        width=width, height=height, pixels=bytes(pixels), dpi=dpi
    )


def _read_ifds(data: bytes) -> list[dict[int, tuple[int, int, int]]]:
    """Walk the IFD chain of a little-endian TIFF and return the tag maps."""
    assert data[:4] == b"II*\x00"
    offset = struct.unpack_from("<I", data, 4)[0]
    ifds = []
    while offset:
        count = struct.unpack_from("<H", data, offset)[0]
        tags = {}
        for i in range(count):
            tag, typ, cnt, value = struct.unpack_from("<HHII", data, offset + 2 + i * 12)
            tags[tag] = (typ, cnt, value)
        ifds.append(tags)
        offset = struct.unpack_from("<I", data, offset + 2 + count * 12)[0]
        assert len(ifds) < 64, "IFD chain does not terminate"
    return ifds


def _strip_bytes(data: bytes, tags: dict[int, tuple[int, int, int]]) -> bytes:
    strip = data[tags[273][2] : tags[273][2] + tags[279][2]]
    return zlib.decompress(strip) if tags[259][2] == 8 else strip


def test_tiff_defaults_to_deflate_and_round_trips_pixels() -> None:
    raster = _page_raster()
    compressed = raster.to_tiff()
    uncompressed = raster.to_tiff(compression="none")

    assert len(compressed) * 4 < len(uncompressed), "deflate must actually compress"
    tags = _read_ifds(compressed)[0]
    assert tags[259][2] == 8  # Compression: Adobe Deflate
    assert tags[262][2] == 2  # PhotometricInterpretation: RGB
    assert tags[256][2] == raster.width
    assert tags[257][2] == raster.height
    assert _strip_bytes(compressed, tags) == raster.pixels
    assert _strip_bytes(uncompressed, _read_ifds(uncompressed)[0]) == raster.pixels


def test_tiff_records_the_render_resolution() -> None:
    raster = _page_raster(dpi=150.0)
    data = raster.to_tiff()
    tags = _read_ifds(data)[0]
    numerator, denominator = struct.unpack_from("<II", data, tags[282][2])
    assert (numerator, denominator) == (150, 1)
    assert tags[296][2] == 2  # ResolutionUnit: inch


def test_grey_and_bilevel_tiff_shrink_and_declare_their_form() -> None:
    raster = _page_raster()
    grey = raster.to_tiff(mode="gray")
    bilevel = raster.to_tiff(mode="bilevel")

    grey_tags = _read_ifds(grey)[0]
    assert grey_tags[277][2] == 1  # SamplesPerPixel
    assert grey_tags[258][2] == 8  # BitsPerSample
    assert _strip_bytes(grey, grey_tags) == raster.to_gray()

    bilevel_tags = _read_ifds(bilevel)[0]
    assert bilevel_tags[258][2] == 1
    assert len(bilevel) < len(grey)


def test_multi_page_tiff_chains_one_ifd_per_page(tmp_path: Path) -> None:
    document = Document()
    for index in range(3):
        document.pages.add().add_text(f"page {index}", 72, 700)
    out = document.save_as_tiff(tmp_path / "all.tif", dpi=72)
    document.dispose()

    ifds = _read_ifds(out.read_bytes())
    assert len(ifds) == 3
    for index, tags in enumerate(ifds):
        assert tags[254][2] == 2  # NewSubfileType: page of a multi-page file
        assert tags[297][2] & 0xFFFF == index + 1  # PageNumber
        assert tags[297][2] >> 16 == 3


def test_multi_page_tiff_honours_the_page_selection(tmp_path: Path) -> None:
    document = Document()
    for _ in range(4):
        document.pages.add()
    out = document.save_as_tiff(tmp_path / "some.tif", pages=[3, 1])
    document.dispose()
    assert len(_read_ifds(out.read_bytes())) == 2


def test_multi_page_tiff_needs_a_page(tmp_path: Path) -> None:
    document = Document()
    document.pages.add()
    with pytest.raises(PdfValidationException):
        document.save_as_tiff(tmp_path / "none.tif", pages=[])
    document.dispose()


def test_jpeg_output_decodes_back_to_the_page(tmp_path: Path) -> None:
    raster = _page_raster(dpi=96.0)
    data = raster.to_jpeg(quality=90)
    assert data[:2] == b"\xff\xd8"

    decoded = decode_jpeg(data)
    assert decoded is not None
    assert (decoded.width, decoded.height) == (raster.width, raster.height)
    assert decoded.components == 3
    # The top row is white and the middle band is black; lossy round-tripping
    # keeps both well clear of the midpoint.
    row = raster.width * 3
    middle = (raster.height // 2) * row + (raster.width // 2) * 3
    assert sum(decoded.samples[:row]) / row > 240
    assert sum(decoded.samples[middle : middle + 3]) / 3 < 40


def test_jpeg_records_the_render_resolution() -> None:
    data = _page_raster(dpi=150.0).to_jpeg()
    marker = data.index(b"JFIF\x00")
    units, x_density, y_density = struct.unpack_from(">BHH", data, marker + 7)
    assert units == 1  # dots per inch
    assert (x_density, y_density) == (150, 150)


def test_grey_jpeg_is_single_component() -> None:
    decoded = decode_jpeg(_page_raster().to_jpeg(mode="gray"))
    assert decoded is not None
    assert decoded.components == 1


def test_bilevel_jpeg_is_rejected() -> None:
    with pytest.raises(PdfValidationException, match="no bilevel mode"):
        _page_raster().to_jpeg(mode="bilevel")


def test_bilevel_png_is_one_bit_deep() -> None:
    raster = _page_raster()
    data = raster.to_png(mode="bilevel")
    assert data[:8] == PNG_MAGIC
    bit_depth, colour_type = struct.unpack_from(">BB", data, 24)
    assert (bit_depth, colour_type) == (1, 0)
    assert len(data) < len(raster.to_png())


def test_bilevel_threshold_selects_black_and_white() -> None:
    """A grey ramp: every pixel at or above the threshold becomes a set bit."""
    ramp = bytes(b for value in (0, 32, 64, 96, 128, 160, 192, 255) for b in (value,) * 3)
    raster = RasterizedPage(width=8, height=1, pixels=ramp, dpi=72.0)
    assert raster.to_bilevel(threshold=128) == bytes([0b00001111])
    assert raster.to_bilevel(threshold=64) == bytes([0b00111111])
    assert raster.to_bilevel(threshold=1) == bytes([0b01111111])


def test_bilevel_rows_are_padded_to_whole_bytes() -> None:
    raster = _page_raster(width=12, height=3)
    assert len(raster.to_bilevel()) == 2 * 3


def test_rendered_page_saves_every_format(tmp_path: Path) -> None:
    """End to end: a real page render through each public save path."""
    document = Document()
    page = document.pages.add()
    page.add_text("Raster output", 72, 700)
    png = page.save_as_image(tmp_path / "page.png", dpi=18)
    tiff = page.save_as_image(tmp_path / "page.tif", dpi=18, mode="bilevel")
    jpeg = document.save_page_as_image(1, tmp_path / "page.jpg", dpi=18, quality=70)
    document.dispose()

    assert png.read_bytes()[:8] == PNG_MAGIC
    assert _read_ifds(tiff.read_bytes())[0][258][2] == 1
    assert jpeg.read_bytes()[:2] == b"\xff\xd8"


@pytest.mark.parametrize("suffix", [".png", ".tif", ".tiff", ".jpg", ".jpeg"])
def test_save_dispatches_on_the_suffix(tmp_path: Path, suffix: str) -> None:
    out = _page_raster().save(tmp_path / f"page{suffix}")
    assert out.exists() and out.stat().st_size > 0
    head = out.read_bytes()[:4]
    if suffix == ".png":
        assert head == PNG_MAGIC[:4]
    elif suffix in (".tif", ".tiff"):
        assert head == b"II*\x00"
    else:
        assert head[:2] == b"\xff\xd8"


def test_save_rejects_an_unknown_suffix(tmp_path: Path) -> None:
    with pytest.raises(PdfValidationException, match="Unsupported raster output"):
        _page_raster().save(tmp_path / "page.gif")


def test_unknown_colour_mode_is_rejected() -> None:
    with pytest.raises(PdfValidationException, match="Unsupported raster colour mode"):
        _page_raster().to_png(mode="cmyk")


def test_unknown_tiff_compression_is_rejected() -> None:
    with pytest.raises(PdfValidationException, match="unsupported TIFF compression"):
        _page_raster().to_tiff(compression="lzw")


def test_write_tiff_rejects_an_empty_sequence() -> None:
    with pytest.raises(ValueError, match="at least one page"):
        write_tiff([])


def test_write_tiff_pads_short_page_data() -> None:
    """A truncated buffer is padded, never read past its end."""
    data = write_tiff([TiffPage(4, 4, "L", b"\x11\x22", 72.0)], compression="none")
    tags = _read_ifds(data)[0]
    assert _strip_bytes(data, tags) == b"\x11\x22" + b"\x00" * 14


def test_bilevel_dithering_produces_different_output() -> None:
    """Floyd-Steinberg dithering should produce different output than simple threshold."""
    # Create a gradient ramp: 0, 32, 64, 96, 128, 160, 192, 255
    ramp = bytes(b for value in (0, 32, 64, 96, 128, 160, 192, 255) for b in (value,) * 3)
    raster = RasterizedPage(width=8, height=1, pixels=ramp, dpi=72.0)

    bilevel_no_dither = raster.to_bilevel(threshold=128, dither=False)
    bilevel_dither = raster.to_bilevel(threshold=128, dither=True)

    # Simple threshold should give 00001111 (first 4 black, last 4 white)
    assert bilevel_no_dither == bytes([0b00001111])
    # Dithered should be different (dithering pattern)
    assert bilevel_dither != bilevel_no_dither


def test_bilevel_dithering_with_threshold_256() -> None:
    """threshold=256 should normalize to 255."""
    # All black pixels
    pixels = bytes([0, 0, 0] * 16)
    raster = RasterizedPage(width=16, height=1, pixels=pixels, dpi=72.0)

    # With threshold=256 (normalized to 255), all black pixels become black
    bilevel = raster.to_bilevel(threshold=256, dither=True)
    # All should be black (0)
    assert bilevel == bytes([0b00000000, 0b00000000])


def test_bilevel_dithering_multi_page_tiff(tmp_path: Path) -> None:
    """Multi-page TIFF should support dithering on each page."""
    document = Document()
    for index in range(2):
        page = document.pages.add()
        page.add_text(f"Page {index}", 72, 700)

    # Save with dithering
    out = document.save_as_tiff(tmp_path / "multi_dither.tif", dpi=72, mode="bilevel", dither=True)
    document.dispose()

    ifds = _read_ifds(out.read_bytes())
    assert len(ifds) == 2
    for tags in ifds:
        assert tags[258][2] == 1  # BitsPerSample: 1 bit


def test_rasterized_page_to_tiff_with_dither(tmp_path: Path) -> None:
    """Direct to_tiff call should support dither parameter."""
    raster = _page_raster()
    data = raster.to_tiff(mode="bilevel", threshold=128, dither=True)

    assert data[:4] == b"II*\x00"
    tags = _read_ifds(data)[0]
    assert tags[258][2] == 1  # BitsPerSample: 1 bit


def test_rasterized_page_to_png_with_dither(tmp_path: Path) -> None:
    """Direct to_png call should support dither parameter."""
    raster = _page_raster()
    data = raster.to_png(mode="bilevel", threshold=128, dither=True)

    assert data[:8] == PNG_MAGIC
    bit_depth, colour_type = struct.unpack_from(">BB", data, 24)
    assert (bit_depth, colour_type) == (1, 0)


def test_rasterized_page_to_webp_with_dither(pillow, tmp_path: Path) -> None:
    """Direct to_webp call should support dither parameter."""
    raster = _page_raster()
    data = raster.to_webp(mode="bilevel", threshold=128, dither=True)

    assert data[:4] == b"RIFF"  # WebP magic


def test_bilevel_dithering_preserves_tonal_range() -> None:
    """With alternating 0/128 pattern, dithering should produce balanced output."""
    # Alternating black (0) and gray (128) - 50% black at threshold=128
    pattern = b""
    for _ in range(8):  # 8 columns
        pattern += bytes([0, 0, 0])  # black
        pattern += bytes([128, 128, 128])  # gray at threshold
    raster = RasterizedPage(width=16, height=1, pixels=pattern, dpi=72.0)

    bilevel = raster.to_bilevel(threshold=128, dither=True)
    # Count white pixels (bits set to 1)
    white_count = 0
    for byte in bilevel:
        white_count += bin(byte).count('1')
    # With dithering on 50% gray, should be around 50% white (8 out of 16)
    # Without dithering, alternating 0/128 at threshold=128 would produce ~50% white too
    # But with Floyd-Steinberg dithering, the pattern should be more balanced
    # Allow some variance due to dithering algorithm, but not this much
    # Floyd-Steinberg dithering on 50% gray gives ~25% white (4 out of 16)
    # Without dithering, alternating 0/128 at threshold=128 gives 50% white (8 out of 16)
    # Accept 3-6 to ensure dithering is active (4 is the expected value)
    assert 3 <= white_count <= 6


def test_from_bilevel_round_trip_with_black_on_white() -> None:
    """from_bilevel should round-trip with to_bilevel when black_on_white=True."""
    # Create a test raster with a pattern
    pattern = bytes([0, 0, 0, 255, 255, 255, 0, 0, 0, 255, 255, 255])  # 4x1 alternating
    raster = RasterizedPage(width=4, height=1, pixels=pattern, dpi=72.0)

    # Convert to bilevel
    bilevel = raster.to_bilevel(threshold=128, dither=False)

    # Create a new raster from bilevel
    raster2 = RasterizedPage.from_bilevel(4, 1, bilevel, dpi=72.0, black_on_white=True)

    # The bilevel output should be the same
    bilevel2 = raster2.to_bilevel(threshold=128, dither=False)
    assert bilevel == bilevel2

    # The pixels should be the same (both black and white at threshold=128)
    assert raster2.pixels == pattern


def test_from_bilevel_round_trip_with_white_on_black() -> None:
    """from_bilevel should round-trip with to_bilevel when black_on_white=False."""
    # Create bilevel data with a pattern where bit 0 = white, bit 1 = black
    # For a 4x1 image: bytes([0x50]) = 0b01010000
    # Bits: 0,1,0,1 (MSB first)
    # With black_on_white=False: bit 0 = white, bit 1 = black
    # So the pattern is: white, black, white, black
    data = bytes([0x50])  # 0b01010000
    raster = RasterizedPage.from_bilevel(4, 1, data, dpi=72.0, black_on_white=False)

    # The round-trip should return the original bilevel data
    # With black_on_white=False, to_bilevel should invert the bits back
    bilevel_back = raster.to_bilevel(threshold=128, dither=False, black_on_white=False)
    assert bilevel_back == data

    # Verify the pixel values
    assert raster.get_pixel(0, 0) == (255, 255, 255)  # bit 0 = 0 = white
    assert raster.get_pixel(1, 0) == (0, 0, 0)        # bit 1 = 1 = black
    assert raster.get_pixel(2, 0) == (255, 255, 255)  # bit 2 = 0 = white
    assert raster.get_pixel(3, 0) == (0, 0, 0)        # bit 3 = 1 = black


def test_from_bilevel_round_trip_inverted() -> None:
    """Round-trip should work with both black_on_white settings."""
    # Test with black_on_white=True
    # For 6x2 image: 6 pixels per row, 1 byte per row
    # 0xC0 = 0b11000000: bits [1,1,0,0,0,0] with padding [0,0]
    data_true = bytes([0xC0, 0xC0])
    raster_true = RasterizedPage.from_bilevel(6, 2, data_true, dpi=72.0, black_on_white=True)
    bilevel_true = raster_true.to_bilevel(threshold=128, dither=False, black_on_white=True)
    assert bilevel_true == data_true

    # Test with black_on_white=False
    # For 6 pixels with black_on_white=False:
    # bit 0 = white, bit 1 = black
    # To get the same visual pattern as black_on_white=True with 0xC0,
    # we need to invert the bits: 0x03 = 0b00000011 -> bits [0,0,1,1,1,1]
    # But we need padding bits to be 0, so 0x03 = 0b00000011 has padding [1,1]
    # The correct inverted pattern with 0 padding is 0x3C = 0b00111100
    # bits [0,0,1,1,1,1] with padding [0,0]
    data_false = bytes([0x3C, 0x3C])
    raster_false = RasterizedPage.from_bilevel(6, 2, data_false, dpi=72.0, black_on_white=False)
    bilevel_false = raster_false.to_bilevel(threshold=128, dither=False, black_on_white=False)
    assert bilevel_false == data_false


def test_from_bilevel_validates_dimensions() -> None:
    """from_bilevel should raise ValueError for non-positive dimensions."""
    data = bytes([0])

    with pytest.raises(ValueError, match="width and height must be positive"):
        RasterizedPage.from_bilevel(0, 10, data)

    with pytest.raises(ValueError, match="width and height must be positive"):
        RasterizedPage.from_bilevel(10, 0, data)

    with pytest.raises(ValueError, match="width and height must be positive"):
        RasterizedPage.from_bilevel(-1, 10, data)

    with pytest.raises(ValueError, match="width and height must be positive"):
        RasterizedPage.from_bilevel(10, -1, data)


def test_from_bilevel_validates_data_length() -> None:
    """from_bilevel should raise ValueError for incorrect data length."""
    # 2x2 image needs 1 byte per row = 2 bytes total
    wrong_length = bytes([0])  # only 1 byte
    with pytest.raises(ValueError, match="data length must be"):
        RasterizedPage.from_bilevel(2, 2, wrong_length)

    # Too long data
    too_long = bytes([0, 0, 0])
    with pytest.raises(ValueError, match="data length must be"):
        RasterizedPage.from_bilevel(2, 2, too_long)


def test_from_bilevel_default_black_on_white() -> None:
    """from_bilevel should default to black_on_white=True."""
    # 2x2 black image: bits = 00, 00 -> bytes([0, 0])
    data = bytes([0, 0])
    raster = RasterizedPage.from_bilevel(2, 2, data)

    # With black_on_white=True, bit 0 should be black
    assert raster.get_pixel(0, 0) == (0, 0, 0)
    assert raster.get_pixel(1, 0) == (0, 0, 0)
    assert raster.get_pixel(0, 1) == (0, 0, 0)
    assert raster.get_pixel(1, 1) == (0, 0, 0)


def test_from_bilevel_inverted_mapping() -> None:
    """from_bilevel should invert colors when black_on_white=False."""
    # 2x2 image with all white bits: 11, 11 -> bytes([0xFF, 0xFF])
    data = bytes([0xFF, 0xFF])

    # With black_on_white=True: bit 1 = white
    raster1 = RasterizedPage.from_bilevel(2, 2, data, black_on_white=True)
    assert raster1.get_pixel(0, 0) == (255, 255, 255)

    # With black_on_white=False: bit 1 = black
    raster2 = RasterizedPage.from_bilevel(2, 2, data, black_on_white=False)
    assert raster2.get_pixel(0, 0) == (0, 0, 0)


def test_from_bilevel_large_image() -> None:
    """from_bilevel should handle larger images with multiple bytes per row."""
    # 10x5 image: 10 pixels per row needs 2 bytes per row (ceil(10/8)=2)
    # First 10 bits per row should be 1 (white), last 6 bits padding
    # Byte 0: 0xFF = 0b11111111 (bits 0-7 are 1)
    # Byte 1: 0xC0 = 0b11000000 (bits 8,9 are 1, bits 10-15 are padding)
    data = bytes([0xFF, 0xC0] * 5)
    raster = RasterizedPage.from_bilevel(10, 5, data)

    # All pixels should be white (bit 1 = white with black_on_white=True)
    for y in range(5):
        for x in range(10):
            assert raster.get_pixel(x, y) == (255, 255, 255)


def test_from_bilevel_preserves_dpi() -> None:
    """from_bilevel should preserve the dpi parameter."""
    # 2x2 image: 1 byte per row = 2 bytes total
    data = bytes([0, 0])
    raster = RasterizedPage.from_bilevel(2, 2, data, dpi=300.0)
    assert raster.dpi == 300.0

    raster_default = RasterizedPage.from_bilevel(2, 2, data)
    assert raster_default.dpi == 72.0
