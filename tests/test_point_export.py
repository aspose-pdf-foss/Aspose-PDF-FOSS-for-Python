"""Tests for Point class export from aspose_pdf module."""


def test_point_is_accessible_from_aspose_pdf():
    """Point can be imported from aspose_pdf module."""
    from aspose_pdf import Point
    assert Point is not None


def test_point_is_the_same_as_color_point():
    """aspose_pdf.Point is the same object as aspose_pdf.color.Point."""
    from aspose_pdf import Point
    from aspose_pdf.color import Point as ColorPoint
    assert Point is ColorPoint


def test_point_in_public_api():
    """Point is listed in __all__ of aspose_pdf module."""
    import aspose_pdf
    assert "Point" in aspose_pdf.__all__


def test_point_constructor():
    """Point can be constructed with x and y coordinates."""
    from aspose_pdf import Point
    p = Point(556, 99)
    assert p.x == 556
    assert p.y == 99


def test_point_default_values():
    """Point defaults to (0, 0)."""
    from aspose_pdf import Point
    p = Point()
    assert p.x == 0.0
    assert p.y == 0.0


def test_point_repr():
    """Point has a readable repr."""
    from aspose_pdf import Point
    p = Point(1.5, 2.5)
    assert repr(p) == "Point(x=1.5, y=2.5)"
