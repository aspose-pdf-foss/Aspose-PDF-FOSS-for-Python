"""Tests for FloatingBox coordinate conversion in PDF output."""

from __future__ import annotations

import io
import re

from aspose_pdf import Color, Document
from aspose_pdf.drawing import Graph, Rectangle
from aspose_pdf.text import TextFragment
from aspose_pdf.text_block import FloatingBox, MarginInfo


def _parse_pdf_text_positions(pdf_bytes: bytes) -> list[tuple[float, float, str]]:
    """Parse PDF content streams to extract text drawing positions.

    Returns a list of (x, y, text) tuples for each text drawing command found.
    The y value is the baseline position in PDF coordinates (from bottom).
    """
    import zlib

    positions: list[tuple[float, float, str]] = []

    # Find all content streams in the PDF
    # Pattern matches object definitions with streams - more flexible version
    pattern = rb'(\d+)\s+(\d+)\s+obj\s*<<([^>]+)>>\s*stream\s*(.*?)\s*endstream\s*endobj'
    for match in re.finditer(pattern, pdf_bytes, re.DOTALL):
        content_raw = match.group(4)

        # Try to decode if compressed (check if it starts with typical compressed content)
        decoded = None
        try:
            if content_raw[:2] == b'\x1f\x8b' or content_raw[:2] == b'\x78\x9c':
                decoded = zlib.decompress(content_raw)
        except zlib.error:
            pass

        # If not decoded, use raw content
        if decoded is None:
            # Try to remove whitespace at ends
            content = content_raw.strip()
        else:
            content = decoded

        # Look for Tm (set text matrix) commands
        # Format: a b c d e f Tm where e=x, f=y
        tm_pattern = rb'(\d+\.?\d*)\s+(\d+\.?\d*)\s+(\d+\.?\d*)\s+(\d+\.?\d*)\s+(-?\d+\.?\d*)\s+(-?\d+\.?\d*)\s*Tm'
        for tm_match in re.finditer(tm_pattern, content):
            # a, b, c, d are matrix values (typically 1, 0, 0, 1 for no transformation)
            x, y = tm_match.group(5), tm_match.group(6)
            x, y = float(x), float(y)

            # Try to find the text content that follows this Tm command
            # Text is typically in the format (text) Tj or (text) TJ after Tm
            following_content = content[tm_match.end():]
            text_match = re.search(rb'\(([^)]*)\)\s*T[jJ]', following_content)
            if text_match:
                text = text_match.group(1).decode('latin-1', errors='ignore')
            else:
                text = ""

            positions.append((x, y, text))

    return positions


def _get_page_box(pdf_bytes: bytes) -> tuple[float, float, float, float]:
    """Get the page's MediaBox from the PDF.

    Returns (left, bottom, right, top) or default A4 size if not found.
    """
    mediabox_match = re.search(rb'/MediaBox\s*\[([^\]]+)\]', pdf_bytes)
    if mediabox_match:
        values = mediabox_match.group(1).split()
        try:
            return tuple(float(v) for v in values)
        except ValueError:
            pass

    # Default A4 size
    return (0.0, 0.0, 612.0, 792.0)


class TestFloatingBoxCoordinates:
    """Tests for FloatingBox coordinate conversion."""

    def test_floating_box_without_explicit_position_renders_on_page(self):
        """Test that FloatingBox without explicit position renders text on page."""
        document = Document()
        page = document.pages.add()

        # Create FloatingBox without explicit position (defaults to left=0, top=0)
        fb = FloatingBox()
        fb.is_need_repeating = False

        # Add some paragraphs
        for i in range(3):
            fb.paragraphs.add(TextFragment(f"Paragraph {i + 1} content"))

        # Add to page without setting position
        page.paragraphs.add(fb)

        # Save and verify
        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        # Verify file was created
        assert len(buffer.read()) > 0

        document.close()

    def test_floating_box_multi_column_renders_correctly(self):
        """Test that multi-column FloatingBox renders text within page bounds.

        This test specifically checks for the issue where text was being
        rendered at y=-15 (off the page) instead of within the page bounds.
        """
        document = Document()
        page = document.pages.add()
        page.page_info.margin = MarginInfo(36, 18, 36, 18)

        fb = FloatingBox()
        fb.is_need_repeating = True

        # Set up multi-column layout similar to the example
        column_count = 3
        spacing = 10
        width = (
            page.page_info.width
            - page.page_info.margin.left
            - page.page_info.margin.right
            - (column_count - 1) * spacing
        )
        column_width = width / 3

        fb.column_info.column_widths = f"{column_width} {column_width} {column_width}"
        fb.column_info.column_spacing = f"{spacing}"
        fb.column_info.column_count = 3

        # Add multiple paragraphs with the text from the example
        phrase = "Lorem ipsum dolor sit amet, consectetur adipiscing elit."
        for _ in range(9):
            fb.paragraphs.add(TextFragment(phrase))

        page.paragraphs.add(fb)

        # Save and verify
        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)
        pdf_data = buffer.read()

        # Get page dimensions
        _, page_bottom, _, page_top = _get_page_box(pdf_data)

        # Parse text positions
        positions = _parse_pdf_text_positions(pdf_data)

        # Check that text is within page bounds
        text_off_page = []
        for x, y, content in positions:
            if content.strip():
                # Text is off page if baseline is below bottom or above top
                text_bottom = y

                if text_bottom < page_bottom or text_bottom > page_top:
                    text_off_page.append((x, y, content[:40]))

        # The issue: text was at y=-15 (off the page below)
        # After fix: text should be within page bounds (not below bottom, not above top)
        assert len(text_off_page) == 0, (
            f"Text found off page: {text_off_page}. "
            f"Page bounds: y={page_bottom} to {page_top}"
        )

        document.close()

    def test_graph_with_top_left_position_renders_correctly(self):
        """Test that Graph with top/left position renders correctly.

        This ensures the Graph coordinate system (which uses PDF coordinates)
        continues to work after the FloatingBox fix.
        """
        document = Document()
        page = document.pages.add()

        graph = Graph(200, 200)
        graph.top = 100
        graph.left = 50

        rect = Rectangle(0, 0, 100, 100)
        rect.graph_info.fill_color = Color.tomato
        graph.shapes.add(rect)

        page.paragraphs.add(graph)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        # Verify file was created
        assert len(buffer.read()) > 0

        document.close()

    def test_floating_box_y_coordinate_conversion(self):
        """Test that y-coordinate conversion is correct for FloatingBox.

        This test verifies that text positioned at top=0 (distance from top)
        is rendered near the top of the page (y near page_height).
        """
        document = Document()
        page = document.pages.add()

        fb = FloatingBox()
        fb.paragraphs.add(TextFragment("Text at top"))

        page.paragraphs.add(fb)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)
        pdf_data = buffer.read()

        # Get page dimensions
        _, page_bottom, _, page_top = _get_page_box(pdf_data)

        # Parse text positions
        positions = _parse_pdf_text_positions(pdf_data)

        # Check that text is within page bounds
        # Text is within page bounds if baseline is between bottom and top
        text_off_page = []
        for x, y, content in positions:
            if content.strip():
                text_bottom = y

                if text_bottom < page_bottom or text_bottom > page_top:
                    text_off_page.append((x, y, content[:40]))

        # The issue: text was at y=-15 (off the page below)
        # After fix: text should be within page bounds (not below bottom, not above top)
        assert len(text_off_page) == 0, (
            f"Text found off page: {text_off_page}. "
            f"Page bounds: y={page_bottom} to {page_top}"
        )

        document.close()

    def test_floating_box_with_explicit_top_position(self):
        """Test FloatingBox with explicit top position renders at correct y.

        When top=100 (100 points from top), the PDF y-coordinate should be
        approximately page_height - 100 - height.
        """
        document = Document()
        page = document.pages.add()

        # Create a floating box with explicit position
        fb = FloatingBox()
        fb._top = 100.0  # 100 points from top
        fb._left = 50.0
        fb._height = 30.0

        fb.paragraphs.add(TextFragment("Text at top=100"))

        page.paragraphs.add(fb)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)
        pdf_data = buffer.read()

        # Get page dimensions
        _, page_bottom, _, page_top = _get_page_box(pdf_data)
        page_height = page_top - page_bottom

        # Parse text positions
        positions = _parse_pdf_text_positions(pdf_data)

        # Find the text and check its y position
        # Expected y = page_height - top - height = page_height - 100 - 30
        expected_y = page_height - 100 - 30

        text_found = False
        for x, y, content in positions:
            if "top=100" in content:
                text_found = True
                # Allow some tolerance for font metrics
                # Text baseline is at y, text extends upward to y+font_size
                # We expect the text to be near expected_y (within ~20 points tolerance)
                assert abs(y - expected_y) < 20, (
                    f"Text y position {y} is not close to expected {expected_y}. "
                    f"top=100, height=30, page_height={page_height}"
                )
                break

        assert text_found, "Expected text not found in PDF"

        document.close()

    def test_floating_box_text_below_page_bottom_detected(self):
        """Test that text positioned below page bottom is detected as off-page.

        This is a regression test for the issue where y=-15 caused text
        to be rendered below the visible page area.
        """
        document = Document()
        page = document.pages.add()

        fb = FloatingBox()
        fb.is_need_repeating = True

        # Multi-column layout from the example
        column_count = 3
        spacing = 10
        width = (
            page.page_info.width
            - page.page_info.margin.left
            - page.page_info.margin.right
            - (column_count - 1) * spacing
        )
        column_width = width / 3

        fb.column_info.column_widths = f"{column_width} {column_width} {column_width}"
        fb.column_info.column_spacing = f"{spacing}"
        fb.column_info.column_count = 3

        phrase = "Lorem ipsum dolor sit amet, consectetur adipiscing elit."
        for _ in range(9):
            fb.paragraphs.add(TextFragment(phrase))

        page.paragraphs.add(fb)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)
        pdf_data = buffer.read()

        _, page_bottom, _, _ = _get_page_box(pdf_data)
        positions = _parse_pdf_text_positions(pdf_data)

        # Check for the specific issue: text at y=-15 or other negative values
        # These would be off the page
        negative_y_texts = []
        for x, y, content in positions:
            if content.strip():
                if y < 0:
                    negative_y_texts.append((x, y, content[:30]))

        assert len(negative_y_texts) == 0, (
            f"Text found with negative y positions (off page): {negative_y_texts}. "
            f"Page bottom is at y={page_bottom}"
        )

        document.close()
