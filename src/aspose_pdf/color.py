"""Colour and gradient support for PDF documents.

A :class:`Color` is a colour in one of the three device spaces an authored
content stream can set without naming a colour space first (ISO 32000-1 8.6.8):
DeviceGray, DeviceRGB and DeviceCMYK. It can be handed to anything that takes a
colour -- ``Page.add_text``, ``Page.draw_rectangle``, ``Page.draw_line``, a
stamp, a redaction overlay -- in place of the plain component tuple those also
accept::

    page.draw_rectangle(x, y, w, h, fill_color=Color.cmyk(0, 0.2, 1, 0.05))
    page.add_text("warning", 72, 700, color=Color.from_hex("#cc3300"))
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeAlias

from aspose_pdf.exceptions import PdfValidationException, UnsupportedFeatureException

# System-defined colors matching Aspose.PDF for .NET's Color class
# Each entry is (name, ARGB hex value)
_COLOR_DEFINITIONS: list[tuple[str, str]] = [
    ("transparent", "#00FFFFFF"),
    ("alice_blue", "#FFF0F8FF"),
    ("antique_white", "#FFFAEBD7"),
    ("aqua", "#FF00FFFF"),
    ("aquamarine", "#FF7FFFD4"),
    ("azure", "#FFF0FFFF"),
    ("beige", "#FFF5F5DC"),
    ("bisque", "#FFFFE4C4"),
    ("black", "#FF000000"),
    ("blanched_almond", "#FFFFEBCD"),
    ("blue", "#FF0000FF"),
    ("blue_violet", "#FF8A2BE2"),
    ("brown", "#FFA52A2A"),
    ("burly_wood", "#FFDEB887"),
    ("cadet_blue", "#FF5F9EA0"),
    ("chartreuse", "#FF7FFF00"),
    ("chocolate", "#FFD2691E"),
    ("coral", "#FFFF7F50"),
    ("cornflower_blue", "#FF6495ED"),
    ("cornsilk", "#FFFFF8DC"),
    ("crimson", "#FFDC143C"),
    ("cyan", "#FF00FFFF"),
    ("dark_blue", "#FF00008B"),
    ("dark_cyan", "#FF008B8B"),
    ("dark_goldenrod", "#FFB8860B"),
    ("dark_gray", "#FFA9A9A9"),
    ("dark_green", "#FF006400"),
    ("dark_khaki", "#FFBDB76B"),
    ("dark_magenta", "#FF8B008B"),
    ("dark_olive_green", "#FF556B2F"),
    ("dark_orange", "#FFFF8C00"),
    ("dark_orchid", "#FF9932CC"),
    ("dark_red", "#FF8B0000"),
    ("dark_salmon", "#FFE9967A"),
    ("dark_sea_green", "#FF8FBC8F"),
    ("dark_slate_blue", "#FF483D8B"),
    ("dark_slate_gray", "#FF2F4F4F"),
    ("dark_turquoise", "#FF00CED1"),
    ("dark_violet", "#FF9400D3"),
    ("deep_pink", "#FFFF1493"),
    ("deep_sky_blue", "#FF00BFFF"),
    ("dim_gray", "#FF696969"),
    ("dodger_blue", "#FF1E90FF"),
    ("firebrick", "#FFB22222"),
    ("floral_white", "#FFFFFAF0"),
    ("forest_green", "#FF228B22"),
    ("fuchsia", "#FFFF00FF"),
    ("gray", "#FF808080"),
    ("gainsboro", "#FFDCDCDC"),
    ("ghost_white", "#FFF8F8FF"),
    ("gold", "#FFFFD700"),
    ("goldenrod", "#FFDAA520"),
    ("green", "#FF008000"),
    ("green_yellow", "#FFADFF2F"),
    ("honeydew", "#FFF0FFF0"),
    ("hot_pink", "#FFFF69B4"),
    ("indian_red", "#FFCD5C5C"),
    ("indigo", "#FF4B0082"),
    ("ivory", "#FFFFFFF0"),
    ("khaki", "#FFF0E68C"),
    ("lavender", "#FFE6E6FA"),
    ("lavender_blush", "#FFFFF0F5"),
    ("lawn_green", "#FF7CFC00"),
    ("lemon_chiffon", "#FFFFFACD"),
    ("light_blue", "#FFADD8E6"),
    ("light_coral", "#FFF08080"),
    ("light_cyan", "#FFE0FFFF"),
    ("light_goldenrod_yellow", "#FFFAFAD2"),
    ("light_green", "#FF90EE90"),
    ("light_pink", "#FFFFB6C1"),
    ("light_salmon", "#FFFFA07A"),
    ("light_sea_green", "#FF20B2AA"),
    ("light_sky_blue", "#FF87CEFA"),
    ("light_slate_gray", "#FF778899"),
    ("light_steel_blue", "#FFB0C4DE"),
    ("light_yellow", "#FFFFFFE0"),
    ("lime", "#FF00FF00"),
    ("lime_green", "#FF32CD32"),
    ("linen", "#FFFAF0E6"),
    ("magenta", "#FFFF00FF"),
    ("maroon", "#FF800000"),
    ("medium_aquamarine", "#FF66CDAA"),
    ("medium_blue", "#FF0000CD"),
    ("medium_orchid", "#FFBA55D3"),
    ("medium_purple", "#FF9370DB"),
    ("medium_sea_green", "#FF3CB371"),
    ("medium_slate_blue", "#FF7B68EE"),
    ("medium_spring_green", "#FF00FA9A"),
    ("medium_turquoise", "#FF48D1CC"),
    ("medium_violet_red", "#FFC71585"),
    ("midnight_blue", "#FF191970"),
    ("mint_cream", "#FFF5FFFA"),
    ("misty_rose", "#FFFFE4E1"),
    ("moccasin", "#FFFFE4B5"),
    ("navajo_white", "#FFFFDEAD"),
    ("navy", "#FF000080"),
    ("old_lace", "#FFFDF5E6"),
    ("olive", "#FF808000"),
    ("olive_drab", "#FF6B8E23"),
    ("orange", "#FFFFA500"),
    ("orange_red", "#FFFF4500"),
    ("orchid", "#FFDA70D6"),
    ("pale_goldenrod", "#FFEEE8AA"),
    ("pale_green", "#FF98FB98"),
    ("pale_turquoise", "#FFAFEEEE"),
    ("pale_violet_red", "#FFDB7093"),
    ("papaya_whip", "#FFFFEFD5"),
    ("peach_puff", "#FFFFDAB9"),
    ("peru", "#FFCD853F"),
    ("pink", "#FFFFC0CB"),
    ("plum", "#FFDDA0DD"),
    ("powder_blue", "#FFB0E0E6"),
    ("purple", "#FF800080"),
    ("red", "#FFFF0000"),
    ("rosy_brown", "#FFBC8F8F"),
    ("royal_blue", "#FF4169E1"),
    ("saddle_brown", "#FF8B4513"),
    ("salmon", "#FFFA8072"),
    ("sandy_brown", "#FFF4A460"),
    ("sea_green", "#FF2E8B57"),
    ("sea_shell", "#FFFFF5EE"),
    ("sienna", "#FFA0522D"),
    ("silver", "#FFC0C0C0"),
    ("sky_blue", "#FF87CEEB"),
    ("slate_blue", "#FF6A5ACD"),
    ("slate_gray", "#FF708090"),
    ("snow", "#FFFFFAFA"),
    ("spring_green", "#FF00FF7F"),
    ("steel_blue", "#FF4682B4"),
    ("tan", "#FFD2B48C"),
    ("teal", "#FF008080"),
    ("thistle", "#FFD8BFD8"),
    ("tomato", "#FFFF6347"),
    ("turquoise", "#FF40E0D0"),
    ("violet", "#FFEE82EE"),
    ("wheat", "#FFF5DEB3"),
    ("white", "#FFFFFFFF"),
    ("white_smoke", "#FFF5F5F5"),
    ("yellow", "#FFFFFF00"),
    ("yellow_green", "#FF9ACD32"),
]

__all__ = ["Color", "ColorValue", "GradientAxialShading", "Point"]

#: What any colour argument in the package accepts: a :class:`Color`, 1/3/4
#: components as a sequence, a single number for grey, or a ``"#rrggbb"`` string.
ColorValue: TypeAlias = "Color | Sequence[float] | str | float"


@dataclass
class Point:
    """Represents a point in 2D space."""

    x: float = 0.0
    y: float = 0.0

    def __repr__(self) -> str:
        return f"Point(x={self.x}, y={self.y})"


class GradientAxialShading:
    """Represents axial (linear) gradient shading.

    This class defines a gradient that varies along a line between two points.

    It is a value object only: a gradient **fill cannot be authored** -- there is
    no shading-pattern writer for it to feed -- so a :class:`Color` carrying one
    raises :class:`~aspose_pdf.exceptions.UnsupportedFeatureException` when a
    drawing operation asks for its components. Axial shadings already *in* a
    document are rendered, exported and read as usual.
    """

    def __init__(
        self,
        start_color: Color,
        end_color: Color,
        start: Point | None = None,
        end: Point | None = None,
    ) -> None:
        """Initialize axial gradient shading.

        Args:
            start_color: The color at the start point.
            end_color: The color at the end point.
            start: The start point of the gradient line. Defaults to (0, 0).
            end: The end point of the gradient line. Defaults to (1, 1).
        """
        self._start_color = start_color
        self._end_color = end_color
        self._start = start if start is not None else Point(0, 0)
        self._end = end if end is not None else Point(1, 1)

    @property
    def start_color(self) -> Color:
        """Get the start color."""
        return self._start_color

    @property
    def end_color(self) -> Color:
        """Get the end color."""
        return self._end_color

    @property
    def start(self) -> Point:
        """Get the start point."""
        return self._start

    @property
    def end(self) -> Point:
        """Get the end point."""
        return self._end


class Color:
    """A colour in one of the three PDF device spaces, or a gradient pattern.

    Build one with :meth:`gray`, :meth:`rgb`, :meth:`from_rgb`, :meth:`cmyk` or
    :meth:`from_hex` rather than through the constructor, whose signature is the
    one ported code uses (``Color(pattern, r, g, b)``) and so keeps RGB in three
    separate arguments.

    :attr:`components` is what a drawing operation reads: one number for grey,
    three for RGB, four for CMYK. Channels are 0..1; :meth:`rgb`, :meth:`from_rgb`
    and :meth:`gray` also take 0..255, as every colour entry point in the package
    does.
    """

    __slots__ = ("_components", "_pattern_color_space")

    def __init__(
        self,
        pattern_color_space: GradientAxialShading | None = None,
        r: float = 0.0,
        g: float = 0.0,
        b: float = 0.0,
    ) -> None:
        """Initialize a color.

        Args:
            pattern_color_space: Optional gradient shading pattern.
            r: Red component (0.0-1.0) for solid colors.
            g: Green component (0.0-1.0) for solid colors.
            b: Blue component (0.0-1.0) for solid colors.
        """
        self._pattern_color_space = pattern_color_space
        self._components: tuple[float, ...] = _channels((r, g, b))

    # -- construction --------------------------------------------------------

    @classmethod
    def gray(cls, value: float) -> Color:
        """A DeviceGray colour: ``0`` is black, ``1`` (or ``255``) is white."""
        return cls._of(_channels((value,)))

    @classmethod
    def from_gray(cls, value: float) -> Color:
        """Alias for :meth:`gray`. Accepts a gray component in the range 0-1 or 0-255 and returns a DeviceGray color."""
        return cls.gray(value)

    @classmethod
    def rgb(cls, r: float, g: float, b: float) -> Color:
        """A DeviceRGB colour, in 0..1 or 0..255."""
        return cls._of(_channels((r, g, b)))

    @classmethod
    def from_rgb(cls, r: float, g: float, b: float) -> Color:
        """Alias for :meth:`rgb`."""
        return cls.rgb(r, g, b)

    @classmethod
    def cmyk(cls, c: float, m: float, y: float, k: float) -> Color:
        """A DeviceCMYK colour, in 0..1 -- the ink fractions, not percentages."""
        return cls._of(_channels((c, m, y, k)))

    @classmethod
    def from_hex(cls, value: str) -> Color:
        """A DeviceRGB colour from ``"#rgb"`` or ``"#rrggbb"``."""
        return cls._of(_channels(value))

    @classmethod
    def from_argb(cls, *args: int) -> Color:
        """Create a Color from ARGB or RGB components.

        Accepts either 3 or 4 integer arguments in the range 0-255:
        - from_argb(r, g, b): RGB color (alpha defaults to opaque)
        - from_argb(a, r, g, b): ARGB color (alpha, red, green, blue)

        The method accepts values in the 0-255 range and normalizes them to 0-1.

        Args:
            *args: Either 3 RGB components or 4 ARGB components (0-255).

        Returns:
            A Color with the RGB components normalized to 0-1 range.

        Example:
            >>> Color.from_argb(244, 180, 0)  # RGB color
            >>> Color.from_argb(128, 244, 180, 0)  # ARGB color with alpha
        """
        if len(args) == 3:
            r, g, b = args
        elif len(args) == 4:
            _, r, g, b = args  # ignore alpha, take RGB
        else:
            raise TypeError(
                f"from_argb() takes 3 or 4 positional arguments ({len(args)} given)"
            )

        # Validate ranges
        for name, value in [("R", r), ("G", g), ("B", b)]:
            if not (0 <= value <= 255):
                raise ValueError(
                    f"Color component {name} must be 0-255, got {value}"
                )

        # Convert 0-255 to 0-1 range and create RGB color
        return cls.rgb(r / 255, g / 255, b / 255)

    @classmethod
    def _of(cls, components: tuple[float, ...]) -> Color:
        """A colour holding *components* exactly, whatever their number."""
        color = cls.__new__(cls)
        color._pattern_color_space = None
        color._components = components
        return color

    # -- the colour itself ---------------------------------------------------

    @property
    def components(self) -> tuple[float, ...]:
        """The colour's channels: 1 for grey, 3 for RGB, 4 for CMYK.

        Raises :class:`~aspose_pdf.exceptions.UnsupportedFeatureException` for a
        colour carrying a gradient, which has no components to paint with and no
        writer to author the pattern it names.
        """
        if self._pattern_color_space is not None:
            raise UnsupportedFeatureException(
                "A gradient (pattern) colour cannot be authored: there is no "
                "shading-pattern writer for it. Use a solid Color, or draw the "
                "gradient as the content you want."
            )
        return self._components

    @property
    def color_space(self) -> str:
        """The device space the colour is in, as its PDF name."""
        return {1: "DeviceGray", 3: "DeviceRGB", 4: "DeviceCMYK"}[
            len(self.components)
        ]

    @property
    def pattern_color_space(self) -> GradientAxialShading | None:
        """Get the pattern color space (gradient)."""
        return self._pattern_color_space

    @property
    def is_opaque(self) -> bool:
        """Return True if the color is opaque (device color), False if it is a gradient/pattern color."""
        return self._pattern_color_space is None

    @is_opaque.setter
    def is_opaque(self, value: bool) -> None:
        raise AttributeError("is_opaque is a read-only property")

    @property
    def r(self) -> float:
        """Get the red component."""
        return self._channel(0)

    @property
    def g(self) -> float:
        """Get the green component."""
        return self._channel(1)

    @property
    def b(self) -> float:
        """Get the blue component."""
        return self._channel(2)

    def _channel(self, index: int) -> float:
        """One RGB channel, or the grey level when that is all there is.

        ``r``, ``g`` and ``b`` are what ported code reads, so a grey colour
        answers its level for all three rather than raising: that is the colour
        it is. A CMYK colour has no RGB channel to hand back and says so instead
        of converting behind the caller's back.
        """
        components = self._components if self._pattern_color_space is None else ()
        if len(components) == 3:
            return components[index]
        if len(components) == 1:
            return components[0]
        raise PdfValidationException(
            "r/g/b are the channels of a grey or RGB colour; this one is "
            f"{self.color_space if components else 'a gradient'}."
        )

    def to_rgb(self) -> tuple[float, float, float]:
        """Return the colour as an RGB 3-tuple of channel values (0..1).

        For RGB colours, returns the components directly.
        For grey colours, replicates the grey level across all three channels.
        For CMYK colours, converts to RGB using the library's internal conversion.

        Raises :class:`~aspose_pdf.exceptions.PdfValidationException` if the colour
        is a gradient (pattern color space).

        Returns:
            A 3-tuple ``(r, g, b)`` with each component in the range 0..1.
        """
        if self.pattern_color_space is not None:
            from aspose_pdf.exceptions import PdfValidationException

            raise PdfValidationException(
                "A gradient (pattern) colour has no RGB equivalent."
            )
        components = self._components
        if len(components) == 3:
            return components
        if len(components) == 1:
            return (components[0], components[0], components[0])
        # CMYK: convert to RGB
        from aspose_pdf.engine.graphics_absorb import _cmyk_rgb

        c, m, y, k = components
        return _cmyk_rgb(c, m, y, k)

    def to_gray(self) -> Color:
        """Return a DeviceGray color whose gray level matches the luminance of this color.

        For an RGB color, the gray level is computed as 0.299*R + 0.587*G + 0.114*B.
        For a CMYK color, the color is first converted to RGB using the library's
        existing conversion, then the same luminance formula is applied.
        For a DeviceGray color, the gray level is preserved.

        Raises :class:`ValueError` if the color is a gradient (pattern color space).
        """
        if self.pattern_color_space is not None:
            raise ValueError(
                "A gradient (pattern) colour has no grayscale equivalent."
            )

        if len(self._components) == 1:
            # Already DeviceGray, return a new instance with the same gray value
            return Color.gray(self._components[0])
        elif len(self._components) == 3:
            # DeviceRGB: apply luminance formula
            r, g, b = self._components
            gray = 0.299 * r + 0.587 * g + 0.114 * b
            return Color.gray(gray)
        else:
            # DeviceCMYK: convert to RGB first using library's existing conversion, then apply luminance
            from aspose_pdf.engine.graphics_absorb import _cmyk_rgb

            c, m, y, k = self._components
            r, g, b = _cmyk_rgb(c, m, y, k)
            gray = 0.299 * r + 0.587 * g + 0.114 * b
            return Color.gray(gray)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Color):
            return NotImplemented
        return (
            self._pattern_color_space is other._pattern_color_space
            and self._components == other._components
        )

    def __hash__(self) -> int:
        return hash((id(self._pattern_color_space), self._components))

    def __repr__(self) -> str:
        if self._pattern_color_space is not None:
            return "Color(pattern_color_space=<gradient>)"
        values = ", ".join(f"{value:g}" for value in self._components)
        return f"Color.{self.color_space[6:].lower()}({values})"

    @classmethod
    def _light_gray_impl(cls) -> Color:
        """A DeviceRGB colour: light gray (192, 192, 192) in 0..255 terms."""
        return cls.rgb(192, 192, 192)

    @classmethod
    def _from_argb_hex(cls, argb_hex: str) -> Color:
        """Create a Color from an ARGB hex string like #FF0000FF.

        The string format is #AARRGGBB where each component is 00-FF.
        The alpha channel is ignored (all system colors are opaque).

        Args:
            argb_hex: ARGB hex string starting with '#'.

        Returns:
            A Color with the RGB components extracted from the hex string.
        """
        # Remove the '#' prefix
        hex_str = argb_hex.lstrip('#')
        if len(hex_str) == 8:
            # ARGB format: skip alpha, take RGB
            r = int(hex_str[2:4], 16)
            g = int(hex_str[4:6], 16)
            b = int(hex_str[6:8], 16)
        elif len(hex_str) == 6:
            # RGB format
            r = int(hex_str[0:2], 16)
            g = int(hex_str[2:4], 16)
            b = int(hex_str[4:6], 16)
        else:
            raise ValueError(f"Invalid hex color: {argb_hex}")
        return cls.rgb(r, g, b)


class _ColorClassProperty:
    """Descriptor to create a class-level property (like Aspose.PDF for .NET's Color.LightGray)."""

    def __init__(self, func):
        self.func = func

    def __get__(self, instance, owner):
        return self.func(owner)


class _GrayColorCallable:
    """A Color that can also be called like a method.

    Aspose.PDF for .NET declares Color.gray as a property (system color #FF808080),
    but the library's existing code uses Color.gray(value) as a method to create
    gray colors. This class wraps a Color to support both behaviors:

    - Color.gray (no args) returns the system gray Color
    - Color.gray(value) creates a DeviceGray color at the specified intensity

    For backward compatibility, when called with a value (e.g., Color.gray(0.25)),
    it creates a DeviceGray color at that intensity. When accessed without calling
    (e.g., fill_color = Color.gray), it returns the system gray color (#FF808080).
    """

    # Preserve the original method's docstring for introspection tools
    __doc__ = """A DeviceGray colour: ``0`` is black, ``1`` (or ``255``) is white.

This class supports both property access (returning system gray #FF808080) and
method calling (creating DeviceGray at specified intensity): ``Color.gray`` or
``Color.gray(value)``.
"""

    def __init__(self, system_color: Color):
        # Store only the components needed for normalize_color to work
        self._components = system_color._components

    @property
    def components(self) -> tuple[float, ...]:
        """Return the components of the system gray color."""
        return self._components

    def __call__(self, value: float) -> Color:
        """Create a DeviceGray color at the specified intensity."""
        from aspose_pdf.engine.content_authoring import normalize_color
        return Color._of(normalize_color((value,)))

    def __repr__(self) -> str:
        return f"Color.rgb({self._components[0]}, {self._components[1]}, {self._components[2]})"

    def __eq__(self, other) -> bool:
        if isinstance(other, _GrayColorCallable):
            return self._components == other._components
        return self._components == other._components if hasattr(other, '_components') else False


# Add system-defined color properties to match Aspose.PDF for .NET's API
# Each entry in _COLOR_DEFINITIONS becomes a class property on Color
def _make_color_property(name: str, argb_hex: str):
    """Create a descriptor that returns the system color for the given name."""
    def getter(cls):
        return cls._from_argb_hex(argb_hex)
    return property(classmethod(getter))

# Add light_gray as a class property to match Aspose.PDF for .NET's API
# This must be done before the loop so that the loop can skip it
Color.light_gray = _ColorClassProperty(lambda cls: cls._light_gray_impl())

# Add all system colors as class properties
for _color_name, _color_argb in _COLOR_DEFINITIONS:
    # Skip if the property already exists (e.g., light_gray was set above)
    if hasattr(Color, _color_name):
        continue
    # Convert snake_case name to PascalCase for the property (e.g., "blue_violet" -> "BlueViolet")
    # But Aspose.PDF for .NET uses camelCase for some colors (like "lightGray")
    # We follow the .NET naming convention from the issue description
    _prop_name = _color_name
    setattr(Color, _prop_name, _ColorClassProperty(lambda cls, name=_color_name, hex=_color_argb: cls._from_argb_hex(hex)))

def _channels(value: str | Sequence[float]) -> tuple[float, ...]:
    """*value* as 0..1 channels, by the rule every colour entry point uses."""
    from aspose_pdf.engine.content_authoring import normalize_color

    return normalize_color(value)


# Add gray as a system color that is also callable for backward compatibility
# Color.gray (no args) returns the system gray Color (#FF808080 = 50% gray)
# Color.gray(value) creates a DeviceGray color at the specified intensity
_gray_system_color = Color._from_argb_hex("#FF808080")
Color.gray = _GrayColorCallable(_gray_system_color)
