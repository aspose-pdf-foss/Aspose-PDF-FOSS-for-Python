"""Optimization option container for the prerelease package."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__ = ["ImageCompressionOptions", "ImageEncoding", "OptimizationOptions"]


class ImageEncoding(Enum):
    """Image encoding types.

    Values:
        UNCHANGED: Don't change encoding
        JPEG: JPEG (DCT) encoding
        FLATE: Flate encoding
        JPEG2000: JPEG2000 (JPX) encoding
    """

    UNCHANGED = "UNCHANGED"
    JPEG = "JPEG"
    FLATE = "FLATE"
    JPEG2000 = "JPEG2000"


@dataclass(slots=True)
class ImageCompressionOptions:
    """Options for image compression.

    Attributes:
        encoding: The image encoding type to use. Defaults to UNCHANGED.
        compress_images: Whether to compress images. Defaults to True.
        image_quality: Quality for JPEG compression (1-100). Defaults to 90.
    """

    encoding: ImageEncoding = ImageEncoding.UNCHANGED
    compress_images: bool = True
    image_quality: int = 90

    def __post_init__(self) -> None:
        if not (1 <= self.image_quality <= 100):
            raise ValueError("image_quality must be between 1 and 100")


@dataclass(slots=True)
class OptimizationOptions:
    remove_unused_objects: bool = True
    remove_unused_streams: bool = True
    allow_reuse_page_content: bool = True
    link_duplicate_streams: bool = True
    unembed_fonts: bool = False
    image_compression_quality: int | None = None
    image_max_dimension: int | None = None
    image_target_dpi: int | None = None
    image_progressive: bool = False
    remove_duplicate_images: bool = True
    compress_fonts: bool = True
    use_object_streams: bool = True
    subset_fonts: bool = False
    image_compression_options: ImageCompressionOptions | None = None

    def __post_init__(self) -> None:
        if self.image_compression_quality is not None and not (
            0 <= self.image_compression_quality <= 100
        ):
            raise ValueError("image_compression_quality must be between 0 and 100")
        if self.image_max_dimension is not None and self.image_max_dimension <= 0:
            raise ValueError("image_max_dimension must be a positive pixel count")
        if self.image_target_dpi is not None and self.image_target_dpi <= 0:
            raise ValueError("image_target_dpi must be a positive DPI value")
        if self.image_compression_options is None:
            self.image_compression_options = ImageCompressionOptions()
        else:
            self.image_compression_options.__post_init__()

    def to_dict(self) -> dict[str, object]:
        result = {
            "remove_unused_objects": self.remove_unused_objects,
            "remove_unused_streams": self.remove_unused_streams,
            "allow_reuse_page_content": self.allow_reuse_page_content,
            "link_duplicate_streams": self.link_duplicate_streams,
            "unembed_fonts": self.unembed_fonts,
            "image_compression_quality": self.image_compression_quality,
            "image_max_dimension": self.image_max_dimension,
            "image_target_dpi": self.image_target_dpi,
            "image_progressive": self.image_progressive,
            "remove_duplicate_images": self.remove_duplicate_images,
            "compress_fonts": self.compress_fonts,
            "use_object_streams": self.use_object_streams,
            "subset_fonts": self.subset_fonts,
        }
        if self.image_compression_options is not None:
            result["image_compression_options"] = {
                "encoding": self.image_compression_options.encoding.value,
                "compress_images": self.image_compression_options.compress_images,
                "image_quality": self.image_compression_options.image_quality,
            }
        return result

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> OptimizationOptions:
        """Construct an OptimizationOptions instance from a dictionary.

        Unrecognized keys are ignored. Missing keys use constructor defaults.
        Raises ValueError if a value has the wrong type or if numeric values
        are out of allowed ranges.

        The valid keys are derived from :meth:`to_dict`, ensuring automatic
        alignment when new fields are added to the class.
        """
        # The valid keys include image_compression_options even if it's None
        # in the default to_dict() output, because it's a valid field
        base_keys = set(cls().to_dict().keys())
        valid_keys = base_keys | {"image_compression_options"}

        # Filter to only valid keys, ignoring unrecognized ones
        filtered_data = {k: v for k, v in data.items() if k in valid_keys}

        # Handle image_compression_options
        if "image_compression_options" in filtered_data:
            ico_data = filtered_data.pop("image_compression_options")
            if isinstance(ico_data, dict):
                ico_kwargs: dict[str, object] = {}
                if "encoding" in ico_data:
                    ico_kwargs["encoding"] = ImageEncoding(ico_data["encoding"])
                if "compress_images" in ico_data:
                    ico_kwargs["compress_images"] = ico_data["compress_images"]
                if "image_quality" in ico_data:
                    ico_kwargs["image_quality"] = ico_data["image_quality"]
                filtered_data["image_compression_options"] = ImageCompressionOptions(
                    **ico_kwargs
                )
            else:
                raise ValueError(
                    "image_compression_options must be a dict or None"
                )

        # Validate types for boolean fields
        bool_fields = {
            "remove_unused_objects",
            "remove_unused_streams",
            "allow_reuse_page_content",
            "link_duplicate_streams",
            "unembed_fonts",
            "image_progressive",
            "remove_duplicate_images",
            "compress_fonts",
            "use_object_streams",
            "subset_fonts",
        }
        for field in bool_fields:
            if field in filtered_data:
                value = filtered_data[field]
                if not isinstance(value, bool):
                    raise ValueError(f"{field} must be a boolean value")

        # Validate types and ranges for integer fields
        if "image_compression_quality" in filtered_data:
            value = filtered_data["image_compression_quality"]
            if value is not None:
                if not isinstance(value, int) or isinstance(value, bool):
                    raise ValueError("image_compression_quality must be an integer or None")
                if not (0 <= value <= 100):
                    raise ValueError("image_compression_quality must be between 0 and 100")

        if "image_max_dimension" in filtered_data:
            value = filtered_data["image_max_dimension"]
            if value is not None:
                if not isinstance(value, int) or isinstance(value, bool):
                    raise ValueError("image_max_dimension must be an integer or None")
                if value <= 0:
                    raise ValueError("image_max_dimension must be a positive pixel count")

        if "image_target_dpi" in filtered_data:
            value = filtered_data["image_target_dpi"]
            if value is not None:
                if not isinstance(value, int) or isinstance(value, bool):
                    raise ValueError("image_target_dpi must be an integer or None")
                if value <= 0:
                    raise ValueError("image_target_dpi must be a positive DPI value")

        return cls(**filtered_data)
