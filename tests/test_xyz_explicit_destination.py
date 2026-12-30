"""Tests for XYZExplicitDestination class for .NET compatibility."""

import pytest

from aspose_pdf import Document, GoToAction
from aspose_pdf.annotations import XYZExplicitDestination


class TestXYZExplicitDestination:
    """Tests for XYZExplicitDestination class."""

    def test_import_from_annotations(self):
        """Test that XYZExplicitDestination can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import XYZExplicitDestination

        assert XYZExplicitDestination is not None

    def test_import_from_main_module(self):
        """Test that XYZExplicitDestination can be imported from aspose_pdf."""
        from aspose_pdf import XYZExplicitDestination

        assert XYZExplicitDestination is not None

    def test_constructor_with_page_number(self):
        """Test XYZExplicitDestination(page_number, left, top, zoom)."""
        destination = XYZExplicitDestination(1, 0.0, 0.0, 0.5)

        assert destination.page == 1
        assert destination.left == 0.0
        assert destination.top == 0.0
        assert destination.zoom == 0.5

    def test_constructor_with_page_number_as_int(self):
        """Test XYZExplicitDestination with integer page number."""
        destination = XYZExplicitDestination(5, 10.5, 20.8, 1.5)

        assert destination.page == 5
        assert destination.left == 10.5
        assert destination.top == 20.8
        assert destination.zoom == 1.5

    def test_constructor_with_page_object(self):
        """Test XYZExplicitDestination(page, left, top, zoom) with Page object."""
        doc = Document()
        page = doc.pages.add()

        destination = XYZExplicitDestination(page, 10.0, 20.0, 1.0)

        assert destination.left == 10.0
        assert destination.top == 20.0
        assert destination.zoom == 1.0
        assert destination.page == 1

    def test_constructor_with_document_and_page_number(self):
        """Test XYZExplicitDestination(document, page_number, left, top, zoom)."""
        doc = Document()
        doc.pages.add()

        destination = XYZExplicitDestination(doc, 1, 10.0, 20.0, 1.5)

        assert destination.left == 10.0
        assert destination.top == 20.0
        assert destination.zoom == 1.5
        assert destination.page == 1

    def test_constructor_with_none_zoom(self):
        """Test XYZExplicitDestination with None zoom."""
        destination = XYZExplicitDestination(1, 0.0, 0.0, None)

        assert destination.page == 1
        assert destination.left == 0.0
        assert destination.top == 0.0
        assert destination.zoom is None

    def test_constructor_invalid_page_number_string(self):
        """Test XYZExplicitDestination with invalid page number raises TypeError."""
        with pytest.raises(TypeError, match="requires either"):
            XYZExplicitDestination("1", 0.0, 0.0, 0.5)

    def test_constructor_invalid_page_number_negative(self):
        """Test XYZExplicitDestination with negative page number raises ValueError."""
        with pytest.raises(ValueError, match="page_number must be a positive integer"):
            XYZExplicitDestination(0, 0.0, 0.0, 0.5)

    def test_constructor_invalid_page_number_zero(self):
        """Test XYZExplicitDestination with zero page number raises ValueError."""
        with pytest.raises(ValueError, match="page_number must be a positive integer"):
            XYZExplicitDestination(0, 0.0, 0.0, 0.5)

    def test_constructor_invalid_left_string(self):
        """Test XYZExplicitDestination with invalid left raises TypeError."""
        with pytest.raises(TypeError, match="left must be a number"):
            XYZExplicitDestination(1, "0.0", 0.0, 0.5)

    def test_constructor_invalid_top_string(self):
        """Test XYZExplicitDestination with invalid top raises TypeError."""
        with pytest.raises(TypeError, match="top must be a number"):
            XYZExplicitDestination(1, 0.0, "0.0", 0.5)

    def test_constructor_invalid_zoom_string(self):
        """Test XYZExplicitDestination with invalid zoom raises TypeError."""
        with pytest.raises(TypeError, match="zoom must be a number"):
            XYZExplicitDestination(1, 0.0, 0.0, "0.5")

    def test_constructor_with_too_few_args(self):
        """Test XYZExplicitDestination with too few arguments works (zoom defaults to None)."""
        # With 3 args, the 4th (zoom) defaults to None, which is valid
        destination = XYZExplicitDestination(1, 0.0, 0.0)
        assert destination.page == 1
        assert destination.left == 0.0
        assert destination.top == 0.0
        assert destination.zoom is None

    def test_constructor_with_too_many_args(self):
        """Test XYZExplicitDestination with too many arguments raises TypeError."""
        with pytest.raises(TypeError, match="XYZExplicitDestination\\(\\) takes 4 arguments"):
            XYZExplicitDestination(1, 0.0, 0.0, 0.5, 1.0)

    def test_constructor_with_document_missing_zoom(self):
        """Test XYZExplicitDestination with document but missing zoom raises TypeError."""
        doc = Document()
        doc.pages.add()
        with pytest.raises(TypeError, match="missing required argument 'zoom'"):
            XYZExplicitDestination(doc, 1, 0.0, 0.0)

    def test_properties(self):
        """Test that properties return correct values."""
        destination = XYZExplicitDestination(3, 100.5, 200.75, 2.0)

        assert destination.page == 3
        assert destination.left == 100.5
        assert destination.top == 200.75
        assert destination.zoom == 2.0

    def test_to_destination(self):
        """Test _to_destination converts to XYZDestination."""
        destination = XYZExplicitDestination(1, 10.0, 20.0, 1.5)
        internal_dest = destination._to_destination()

        assert internal_dest.page == 1
        assert internal_dest.left == 10.0
        assert internal_dest.top == 20.0
        assert internal_dest.zoom == 1.5

    def test_go_to_action_with_xyz_explicit_destination(self):
        """Test GoToAction with XYZExplicitDestination."""
        destination = XYZExplicitDestination(1, 0.0, 0.0, 0.5)
        action = GoToAction(destination)

        assert action.destination is not None
        assert action.destination.page == 1

    def test_document_open_action_with_xyz_explicit_destination(self):
        """Test document.open_action with GoToAction and XYZExplicitDestination."""
        doc = Document()
        doc.pages.add()

        action = GoToAction(XYZExplicitDestination(1, 0.0, 0.0, 0.5))
        doc.open_action = action

        # Verify the open action was set
        assert doc.open_action is not None
        assert doc.open_action.destination.page == 1

    def test_roundtrip_save_and_load(self):
        """Test that XYZExplicitDestination survives save and load."""
        doc = Document()
        doc.pages.add()

        action = GoToAction(XYZExplicitDestination(1, 10.0, 20.0, 1.5))
        doc.open_action = action

        # Save and reload
        import io
        buffer = io.BytesIO()
        doc.save(buffer)
        buffer.seek(0)

        with Document(buffer) as reloaded:
            assert reloaded.open_action is not None
            assert reloaded.open_action.destination.page == 1

    def test_integer_as_page_number(self):
        """Test that integers work as page numbers."""
        destination = XYZExplicitDestination(1, 10, 20, 1)
        assert destination.page == 1
        assert destination.left == 10.0
        assert destination.top == 20.0
        assert destination.zoom == 1.0

    def test_integer_as_coordinates(self):
        """Test that integers work as coordinates."""
        destination = XYZExplicitDestination(1, 10, 20, 1)
        assert destination.page == 1
        assert destination.left == 10.0
        assert destination.top == 20.0
        assert destination.zoom == 1.0
