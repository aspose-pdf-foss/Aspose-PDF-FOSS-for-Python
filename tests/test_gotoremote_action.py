"""Tests for GoToRemoteAction class and LinkAnnotation.action property."""

from __future__ import annotations

import io

import pytest

from aspose_pdf import Document, FitDestination
from aspose_pdf.annotations import GoToRemoteAction, LinkAnnotation
from aspose_pdf.forms import Rectangle


class TestGoToRemoteAction:
    """Tests for the GoToRemoteAction class."""

    def test_constructor_with_page_number(self):
        """GoToRemoteAction constructor accepts a remote_pdf and page number."""
        action = GoToRemoteAction("sample.pdf", 1)
        assert action.remote_pdf == "sample.pdf"
        assert action.remote_page_number == 1
        assert action.destination == 1

    def test_constructor_with_named_destination(self):
        """GoToRemoteAction constructor accepts a remote_pdf and destination name."""
        action = GoToRemoteAction("sample.pdf", "chapter-2")
        assert action.remote_pdf == "sample.pdf"
        assert action.destination == "chapter-2"
        assert action.remote_page_number is None

    def test_constructor_with_destination_object(self):
        """GoToRemoteAction constructor accepts a Destination object."""
        dest = FitDestination(5)
        action = GoToRemoteAction("sample.pdf", dest)
        assert action.remote_pdf == "sample.pdf"
        assert action.destination == dest
        assert action.remote_page_number is None

    def test_remote_pdf_attribute_is_stored(self):
        """The remote_pdf is stored and accessible."""
        action = GoToRemoteAction("other.pdf", 1)
        assert action.remote_pdf == "other.pdf"

    def test_constructor_rejects_non_string_remote_pdf(self):
        """GoToRemoteAction raises TypeError for non-string remote_pdf."""
        for value in [123, 1.5, True, [], {}, None]:
            with pytest.raises(TypeError, match="remote_pdf"):
                GoToRemoteAction(value, 1)

    def test_internal_action_conversion_rejects_invalid_destination(self):
        """_to_internal_action raises TypeError for invalid destination type."""
        action = GoToRemoteAction("sample.pdf", "valid")
        # Test with a truly invalid type
        action._remote_destination = 123.456
        with pytest.raises(TypeError, match="remote destination"):
            action._to_internal_action()

    def test_new_window_property(self):
        """new_window property can be set and retrieved."""
        action = GoToRemoteAction("sample.pdf", 1)
        assert action.new_window is None

        action.new_window = True
        assert action.new_window is True

        action.new_window = False
        assert action.new_window is False

        action.new_window = None
        assert action.new_window is None

    def test_new_window_rejects_invalid_value(self):
        """new_window setter raises TypeError for non-bool values."""
        action = GoToRemoteAction("sample.pdf", 1)
        for value in [123, 1.5, "true", [], {}, "Yes"]:
            with pytest.raises(TypeError, match="new_window"):
                action.new_window = value

    def test_eq_comparison(self):
        """GoToRemoteAction supports equality comparison."""
        action1 = GoToRemoteAction("sample.pdf", 1)
        action2 = GoToRemoteAction("sample.pdf", 1)
        action3 = GoToRemoteAction("other.pdf", 1)
        action4 = GoToRemoteAction("sample.pdf", 2)

        assert action1 == action2
        assert action1 != action3
        assert action1 != action4
        assert action1 != "not an action"

    def test_repr(self):
        """GoToRemoteAction has a string representation."""
        action1 = GoToRemoteAction("sample.pdf", 1)
        assert "GoToRemoteAction" in repr(action1)
        assert "sample.pdf" in repr(action1)

        action2 = GoToRemoteAction("sample.pdf", "chapter")
        assert "chapter" in repr(action2)

        action3 = GoToRemoteAction("sample.pdf")
        assert repr(action3) == "GoToRemoteAction('sample.pdf')"

    def test_internal_action_conversion_with_page_number(self):
        """_to_internal_action converts page number to FitDestination."""
        action = GoToRemoteAction("sample.pdf", 1)
        internal = action._to_internal_action()
        assert internal.file == "sample.pdf"
        assert internal.destination.page == 1

    def test_internal_action_conversion_with_destination(self):
        """_to_internal_action preserves Destination objects."""
        dest = FitDestination(5)
        action = GoToRemoteAction("sample.pdf", dest)
        internal = action._to_internal_action()
        assert internal.file == "sample.pdf"
        assert internal.destination == dest

    def test_internal_action_conversion_with_name(self):
        """_to_internal_action preserves string destination names."""
        action = GoToRemoteAction("sample.pdf", "chapter")
        internal = action._to_internal_action()
        assert internal.file == "sample.pdf"
        assert internal.destination == "chapter"

    def test_spec_generation(self):
        """_spec generates the correct PDF action dictionary."""
        action = GoToRemoteAction("sample.pdf", 1)
        spec = action._spec()
        assert spec["S"] == "GoToR"
        assert spec["F"] == "sample.pdf"
        assert spec["D"] == FitDestination(1)

    def test_spec_generation_with_new_window(self):
        """_spec includes NewWindow when set."""
        action = GoToRemoteAction("sample.pdf", 1)
        action.new_window = True
        spec = action._spec()
        assert spec["NewWindow"] is True


class TestLinkAnnotationActionPropertyGoToRemote:
    """Tests for the LinkAnnotation.action property with GoToRemoteAction."""

    @pytest.fixture
    def document(self):
        """Create a new Document for testing."""
        with Document() as doc:
            doc.pages.add()
            yield doc

    def test_action_setter_with_GoToRemoteAction(self, document):
        """Setting action with GoToRemoteAction stores it correctly."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        action = GoToRemoteAction("sample.pdf", 1)
        link.action = action

        # Verify via get_property
        stored = link.get_property("A")
        assert stored["S"] == "GoToR"
        assert stored["F"] == "sample.pdf"
        assert stored["D"] == FitDestination(1)

    def test_action_setter_with_GoToRemoteAction_and_name(self, document):
        """Setting action with GoToRemoteAction and name stores it correctly."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        action = GoToRemoteAction("sample.pdf", "chapter-2")
        link.action = action

        stored = link.get_property("A")
        assert stored["S"] == "GoToR"
        assert stored["F"] == "sample.pdf"
        assert stored["D"] == "chapter-2"

    def test_action_setter_with_GoToRemoteAction_and_new_window(self, document):
        """Setting action with GoToRemoteAction and new_window stores it correctly."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        action = GoToRemoteAction("sample.pdf", 1)
        action.new_window = True
        link.action = action

        stored = link.get_property("A")
        assert stored["NewWindow"] is True

    def test_action_getter_with_GoToRemoteAction(self, document):
        """Getter returns the stored action dict for GoToRemoteAction."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        action = GoToRemoteAction("sample.pdf", 1)
        link.action = action

        stored = link.get_property("A")
        assert stored == action._spec()

    def test_import_from_annotations(self):
        """GoToRemoteAction can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import GoToRemoteAction

        action = GoToRemoteAction("sample.pdf", 1)
        assert action.remote_pdf == "sample.pdf"
        assert action.remote_page_number == 1


class TestGoToRemoteActionRoundTrip:
    """Tests for GoToRemoteAction through save and load."""

    @pytest.fixture
    def document(self):
        """Create a new Document for testing."""
        with Document() as doc:
            doc.pages.add()
            yield doc

    def test_action_round_trip_through_save_load(self, document, tmp_path):
        """GoToRemoteAction survives save and load round-trip."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        action = GoToRemoteAction("sample.pdf", 1)
        link.action = action
        page.annotations.append(link)

        # Save to bytes
        with io.BytesIO() as output:
            document.save(output)
            pdf_bytes = output.getvalue()

        # Reload and verify
        with Document(pdf_bytes) as reopened:
            reopened_page = reopened.pages[1]
            stored_link = reopened_page.annotations[0]
            stored = stored_link.get_property("A")

            assert stored["S"] == "GoToR"
            assert stored["F"] == "sample.pdf"
            assert stored["D"] == FitDestination(1)

    def test_action_round_trip_with_new_window(self, document, tmp_path):
        """GoToRemoteAction with new_window survives save and load."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        action = GoToRemoteAction("sample.pdf", 1)
        action.new_window = True
        link.action = action
        page.annotations.append(link)

        # Save to bytes
        with io.BytesIO() as output:
            document.save(output)
            pdf_bytes = output.getvalue()

        # Reload and verify
        with Document(pdf_bytes) as reopened:
            reopened_page = reopened.pages[1]
            stored_link = reopened_page.annotations[0]
            stored = stored_link.get_property("A")

            assert stored["S"] == "GoToR"
            assert stored["F"] == "sample.pdf"
            assert stored["NewWindow"] is True
