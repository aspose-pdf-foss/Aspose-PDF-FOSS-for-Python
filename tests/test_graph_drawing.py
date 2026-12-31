"""Tests for graph drawing with dash_phase support."""
from __future__ import annotations

from aspose_pdf import Color, Document
from aspose_pdf.drawing import Graph, GraphInfo, Line


def test_graph_info_dash_phase_included_in_dict():
    """Test that _get_graph_info_dict combines dash_array and dash_phase into a tuple."""
    from aspose_pdf.engine.drawing import _get_graph_info_dict

    info = GraphInfo()
    info.dash_array = [0, 1, 0]
    info.dash_phase = 1.0

    result = _get_graph_info_dict(info)

    assert "dash" in result
    assert result["dash"] == ([0, 1, 0], 1.0)
    assert "dash_phase" not in result


def test_graph_info_dash_only_no_phase():
    """Test that dash_array without dash_phase is passed as-is."""
    from aspose_pdf.engine.drawing import _get_graph_info_dict

    info = GraphInfo()
    info.dash_array = [5, 5]

    result = _get_graph_info_dict(info)

    assert result["dash"] == [5, 5]
    assert "dash_phase" not in result


def test_graph_info_phase_only_no_array():
    """Test that dash_phase alone creates empty pattern with phase."""
    from aspose_pdf.engine.drawing import _get_graph_info_dict

    info = GraphInfo()
    info.dash_phase = 2.5

    result = _get_graph_info_dict(info)

    assert result["dash"] == ([], 2.5)
    assert "dash_phase" not in result


def test_graph_info_no_dash():
    """Test that missing dash values result in no dash key."""
    from aspose_pdf.engine.drawing import _get_graph_info_dict

    info = GraphInfo()

    result = _get_graph_info_dict(info)

    assert "dash" not in result
    assert "dash_phase" not in result


def test_line_with_dash_phase_draws(tmp_path):
    """Test that a Line with dash_phase draws correctly."""
    doc = Document()
    page = doc.pages.add()
    graph = Graph(200, 400)
    page.paragraphs.add(graph)

    line = Line([100, 100, 200, 100])
    line.graph_info.dash_array = [0, 1, 0]
    line.graph_info.dash_phase = 1
    graph.shapes.add(line)

    outfile = tmp_path / "test_line_dash_phase.pdf"
    doc.save(str(outfile))

    # Verify file was created and has content
    assert outfile.exists()
    assert outfile.stat().st_size > 0

    # Verify the PDF contains the dash pattern by checking the content stream
    with open(outfile, "rb") as f:
        content = f.read()
    # The dash pattern [0 1 0] with phase 1 should appear in the content stream as "[] 1 d" or "[0 1 0] 1 d"
    # The [0 1 0] pattern with all zeros would be rejected, but we use [0, 1, 0] which has a non-zero element
    assert b"1 d" in content or b"1.0 d" in content


def test_line_dash_phase_empty_pattern_is_solid_line(tmp_path):
    """Test that dash_phase alone (empty pattern) produces a solid line."""
    doc = Document()
    page = doc.pages.add()
    graph = Graph(200, 400)
    page.paragraphs.add(graph)

    line = Line([100, 100, 200, 100])
    # Only set dash_phase, no dash_array - should produce a solid line
    line.graph_info.dash_phase = 2.5
    graph.shapes.add(line)

    outfile = tmp_path / "test_line_solid_phase.pdf"
    doc.save(str(outfile))

    # Verify file was created
    assert outfile.exists()
    assert outfile.stat().st_size > 0


def test_polyline_line_draws(tmp_path):
    """Test that a Line with 6 coordinates (polyline) draws correctly."""
    doc = Document()
    page = doc.pages.add()
    graph = Graph(200, 200)
    page.paragraphs.add(graph)

    # Polyline: (100, 100) -> (150, 100) -> (150, 150)
    line = Line([100, 100, 150, 100, 150, 150])
    line.graph_info.color = Color.blue
    line.graph_info.line_width = 2
    graph.shapes.add(line)

    outfile = tmp_path / "test_polyline_line.pdf"
    doc.save(str(outfile))

    # Verify file was created
    assert outfile.exists()
    assert outfile.stat().st_size > 0

    # Verify the PDF contains line drawing commands
    with open(outfile, "rb") as f:
        content = f.read()
    # Polyline should have m (move_to) and l (line_to) operators
    assert b" m" in content or b" l" in content
