"""Page rotation values.

This module provides the :class:`Rotation` enumeration used to set page rotation
in degrees, matching Aspose.PDF for Python via .NET's API.
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass

__all__ = ["Rotation"]


class Rotation(Enum):
    """The rotation of a page in degrees.

    Values:
        NONE: No rotation (0 degrees).
        ON90: Rotated 90 degrees clockwise.
        ON180: Rotated 180 degrees.
        ON270: Rotated 270 degrees clockwise.
        ON360: Rotated 360 degrees clockwise (equivalent to NONE).
    """

    NONE = 0
    """No rotation (0 degrees)."""

    ON90 = 90
    """Rotated 90 degrees clockwise."""

    ON180 = 180
    """Rotated 180 degrees."""

    ON270 = 270
    """Rotated 270 degrees clockwise."""

    ON360 = 360
    """Rotated 360 degrees clockwise (equivalent to NONE)."""

    # Lowercase aliases for Aspose.PDF for .NET API compatibility
    none = NONE
    """Alias for NONE (lowercase for API compatibility)."""

    on90 = ON90
    """Alias for ON90 (lowercase for API compatibility)."""

    on180 = ON180
    """Alias for ON180 (lowercase for API compatibility)."""

    on270 = ON270
    """Alias for ON270 (lowercase for API compatibility)."""

    on360 = ON360
    """Alias for ON360 (lowercase for API compatibility)."""

    def __int__(self) -> int:
        """Return the rotation as degrees."""
        return self.value

    def __str__(self) -> str:
        """Return the rotation name."""
        return self.name
