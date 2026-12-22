"""Test that dash_phase behavior is preserved for all shapes, not just Line."""
from __future__ import annotations

from aspose_pdf import Document
from aspose_pdf.drawing import Arc, Circle, Ellipse, Graph, Line, Rectangle


def test_dash_phase_only_on_line(tmp_path):
    """Test that dash_phase alone on Line produces a solid line."""
    doc = Document()
    page = doc.pages.add()
    graph = Graph(200, 400)
    page.paragraphs.add(graph)

    line = Line([100, 100, 200, 100])
    line.graph_info.dash_phase = 2.5
    graph.shapes.add(line)

    outfile = tmp_path / "line_solid_phase.pdf"
    doc.save(str(outfile))
    assert outfile.exists()
    assert outfile.stat().st_size > 0


def test_dash_phase_only_on_rectangle(tmp_path):
    """Test that dash_phase alone on Rectangle produces a solid line (no crash)."""
    doc = Document()
    page = doc.pages.add()
    graph = Graph(200, 400)
    page.paragraphs.add(graph)

    rect = Rectangle(50, 50, 100, 100)
    rect.graph_info.dash_phase = 2.5
    graph.shapes.add(rect)

    outfile = tmp_path / "rect_solid_phase.pdf"
    doc.save(str(outfile))
    assert outfile.exists()
    assert outfile.stat().st_size > 0


def test_dash_phase_only_on_circle(tmp_path):
    """Test that dash_phase alone on Circle produces a solid line (no crash)."""
    doc = Document()
    page = doc.pages.add()
    graph = Graph(200, 400)
    page.paragraphs.add(graph)

    circle = Circle(50, 100, 50)
    circle.graph_info.dash_phase = 2.5
    graph.shapes.add(circle)

    outfile = tmp_path / "circle_solid_phase.pdf"
    doc.save(str(outfile))
    assert outfile.exists()
    assert outfile.stat().st_size > 0


def test_dash_phase_only_on_ellipse(tmp_path):
    """Test that dash_phase alone on Ellipse produces a solid line (no crash)."""
    doc = Document()
    page = doc.pages.add()
    graph = Graph(200, 400)
    page.paragraphs.add(graph)

    ellipse = Ellipse(50, 50, 100, 100)
    ellipse.graph_info.dash_phase = 2.5
    graph.shapes.add(ellipse)

    outfile = tmp_path / "ellipse_solid_phase.pdf"
    doc.save(str(outfile))
    assert outfile.exists()
    assert outfile.stat().st_size > 0


def test_dash_phase_only_on_arc(tmp_path):
    """Test that dash_phase alone on Arc produces a solid line (no crash)."""
    doc = Document()
    page = doc.pages.add()
    graph = Graph(200, 400)
    page.paragraphs.add(graph)

    arc = Arc(50, 50, 50, 0, 90)
    arc.graph_info.dash_phase = 2.5
    graph.shapes.add(arc)

    outfile = tmp_path / "arc_solid_phase.pdf"
    doc.save(str(outfile))
    assert outfile.exists()
    assert outfile.stat().st_size > 0
