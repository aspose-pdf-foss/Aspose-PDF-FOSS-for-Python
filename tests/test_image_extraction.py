import pytest

from aspose_pdf.images import (
    ColorType,
    ImagePlacement,
    ImagePlacementAbsorber,
    Rectangle,
)


class DummyPage:
    """Simple page mock with various image containers."""

    def __init__(self):
        self.image_placements = []
        self.images = {}
        self.resources = {}


def test_visit_finds_images():
    # Prepare a page with images in three supported locations.
    page = DummyPage()
    # Direct ImagePlacement list
    placement = ImagePlacement(name="direct_img", image_data=b"AAA")
    page.image_placements.append(placement)
    # images dict
    page.images["dict_img"] = b"BBB"
    # resources XObject dict
    page.resources["XObject"] = {"res_img": b"CCC"}

    absorber = ImagePlacementAbsorber()
    absorber.visit(page)

    names = {p.name for p in absorber.image_placements}
    assert names == {"direct_img", "dict_img", "res_img"}


def test_visit_no_images():
    page = DummyPage()  # No image data added
    absorber = ImagePlacementAbsorber()
    absorber.visit(page)
    assert absorber.image_placements == []


def test_image_placement_rect_resolution_rotation_matrix():
    """ImagePlacement exposes rectangle, resolution, rotation, and matrix properties."""
    from aspose_pdf.images import DEFAULT_IMAGE_DPI, ImagePlacement

    # Default values when not set
    p = ImagePlacement(name="img1", image_data=b"data")
    assert p.rectangle.x == 0 and p.rectangle.width == 0 and p.rectangle.height == 0
    assert p.resolution == (DEFAULT_IMAGE_DPI, DEFAULT_IMAGE_DPI)
    assert p.rotation == 0
    assert p.matrix == (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

    # With explicit geometry
    rect = Rectangle(10, 20, 100, 50)
    matrix = (2.0, 0.0, 0.0, 2.0, 10.0, 20.0)
    p2 = ImagePlacement(
        name="img2",
        image_data=b"xxx",
        page_index=2,
        rect=rect,
        resolution=(150.0, 150.0),
        rotation=90,
        matrix=matrix,
    )
    assert p2.rectangle.x == 10 and p2.rectangle.y == 20
    assert p2.rectangle.width == 100 and p2.rectangle.height == 50
    assert p2.resolution == (150.0, 150.0)
    assert p2.rotation == 90
    assert p2.matrix == matrix


def test_save_writes_image_file(tmp_path):
    """The save method should write the image bytes to the given file path."""
    # Minimal PNG header (just for the test, content is not validated as an image)
    image_bytes = b"\x89PNG\r\n\x1a\n"
    placement = ImagePlacement(name="test", image_data=image_bytes)

    output_file = tmp_path / "output.png"
    placement.save(output_file)

    assert output_file.is_file(), "The file was not created"
    assert output_file.read_bytes() == image_bytes


def test_save_invalid_path_raises_type_error():
    """Passing a non‑string, non‑path‑like object should raise TypeError."""
    placement = ImagePlacement(name="test", image_data=b"data")
    with pytest.raises(TypeError):
        placement.save(12345)  # Invalid path type


def test_save_on_disposed_instance_raises_runtime_error():
    """If the instance is marked as disposed, save should raise."""
    placement = ImagePlacement(name="test", image_data=b"data")
    placement.dispose()
    with pytest.raises(Exception):
        placement.save("unused_path.png")


def test_image_placement_lifecycle_releases_payload_and_is_idempotent():
    placement = ImagePlacement(
        name="test",
        image_data=b"payload",
        meta={"width": 2},
    )

    placement.close()
    placement.dispose()

    assert placement._image_data == b""
    assert placement._meta is None
    assert "disposed=True" in repr(placement)
    with pytest.raises(Exception, match="disposed"):
        _ = placement.image_data
    with pytest.raises(Exception, match="disposed"):
        _ = placement.width


def test_image_placement_context_manager_disposes_on_exit():
    with ImagePlacement(name="test", image_data=b"payload") as placement:
        assert placement.image_data == b"payload"

    with pytest.raises(Exception, match="disposed"):
        placement.replace(b"new")


def test_replace_image_updates_content():
    original = b"original_image_bytes"
    new = b"new_image_bytes"
    placement = ImagePlacement(name="img1", image_data=original)
    assert placement.image_data == original
    placement.replace(new)
    assert placement.image_data == new


def test_replace_invalid_image_data_type():
    placement = ImagePlacement(name="img2", image_data=b"data")
    with pytest.raises(TypeError):
        placement.replace("not bytes")
    with pytest.raises(Exception):
        placement.replace(b"")


def test_image_placement_image_property_returns_ximage():
    """ImagePlacement.image returns an XImage object with color type and name."""
    placement = ImagePlacement(name="test_img", image_data=b"xxx")
    ximage = placement.image

    assert ximage is not None
    assert ximage.get_name_in_collection() == "test_img"
    assert ximage.get_color_type() == ColorType.RGB  # Default when no metadata


def test_image_placement_image_get_color_type_grayscale():
    """get_color_type returns GRAYSCALE for gray color space."""
    placement = ImagePlacement(
        name="gray_img", image_data=b"yyy", meta={"cs_kind": "gray"}
    )
    ximage = placement.image

    assert ximage.get_color_type() == ColorType.GRAYSCALE


def test_image_placement_image_get_color_type_rgb():
    """get_color_type returns RGB for rgb color space."""
    placement = ImagePlacement(
        name="rgb_img", image_data=b"zzz", meta={"cs_kind": "rgb"}
    )
    ximage = placement.image

    assert ximage.get_color_type() == ColorType.RGB


def test_image_placement_image_get_color_type_default_rgb():
    """get_color_type returns RGB when no metadata is available."""
    placement = ImagePlacement(name="no_meta_img", image_data=b"abc")
    ximage = placement.image

    assert ximage.get_color_type() == ColorType.RGB


def test_image_placement_image_get_alternative_text_empty_when_no_page():
    """get_alternative_text returns empty list when page is None."""
    placement = ImagePlacement(name="img", image_data=b"xxx")
    ximage = placement.image

    assert ximage.get_alternative_text(None) == []


def test_image_placement_image_get_alternative_text_from_xobject():
    """get_alternative_text returns Alt text from XObject dictionary."""
    from aspose_pdf.engine.cos import PdfName, PdfString
    from aspose_pdf.images import ImagePlacement

    # Create a mock engine that returns resources with XObject containing /Alt
    class MockXObject:
        """Mock XObject with /Alt entry in mapping."""
        def __init__(self, alt_text):
            self.mapping = {}
            self.mapping[PdfName("Alt")] = PdfString(alt_text)

    class MockEngine:
        def _get_page_resources(self, page_idx):
            # Return resources dict with PdfName keys (as _convert_cos_to_dict does)
            return {
                PdfName("XObject"): {
                    "alt_img": MockXObject("Line 1\nLine 2")
                }
            }

    placement = ImagePlacement(
        name="alt_img",
        image_data=b"xxx",
        meta={"cs_kind": "rgb"},
        engine=MockEngine(),
    )
    ximage = placement.image

    # Create a mock page (not used directly since engine._get_page_resources is called)
    class MockPage:
        pass

    mock_page = MockPage()
    result = ximage.get_alternative_text(mock_page)

    assert result == ["Line 1", "Line 2"]
