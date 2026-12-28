"""Tests for GoToURIAction class and LinkAnnotation.action property."""

from __future__ import annotations

import io
import re

import pytest

from aspose_pdf import Document
from aspose_pdf.annotations import GoToURIAction, LinkAnnotation
from aspose_pdf.forms import Rectangle


class TestGoToURIAction:
    """Tests for the GoToURIAction class."""

    def test_constructor_with_valid_uri(self):
        """GoToURIAction constructor accepts a URI string."""
        action = GoToURIAction("https://docs.aspose.com/pdf/python")
        assert action.uri == "https://docs.aspose.com/pdf/python"

    def test_constructor_with_various_uris(self):
        """GoToURIAction works with different URI formats."""
        for uri in [
            "https://example.com",
            "http://example.com/page",
            "https://docs.aspose.com/pdf/python",
            "https://example.com/path?query=value&other=1",
        ]:
            action = GoToURIAction(uri)
            assert action.uri == uri

    def test_uri_attribute_is_stored(self):
        """The URI is stored and accessible via the uri attribute."""
        uri = "https://test.com"
        action = GoToURIAction(uri)
        assert action.uri == uri

    def test_constructor_rejects_non_string(self):
        """GoToURIAction raises TypeError for non-string uri."""
        for value in [123, 1.5, True, [], {}, None]:
            with pytest.raises(TypeError, match="uri"):
                GoToURIAction(value)


class TestLinkAnnotationActionProperty:
    """Tests for the LinkAnnotation.action property."""

    @pytest.fixture
    def document(self):
        """Create a new Document for testing."""
        with Document() as doc:
            doc.pages.add()
            yield doc

    def test_action_setter_with_GoToURIAction(self, document):
        """Setting action with GoToURIAction stores it correctly."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        action = GoToURIAction("https://docs.aspose.com/pdf/python")
        link.action = action

        # Verify via get_property
        stored = link.get_property("A")
        assert stored == {"S": "URI", "URI": "https://docs.aspose.com/pdf/python"}

    def test_action_setter_with_dict(self, document):
        """Setting action with a dict stores it correctly."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        action_dict = {"S": "URI", "URI": "https://example.com"}
        link.action = action_dict

        stored = link.get_property("A")
        assert stored == action_dict

    def test_action_setter_with_none(self, document):
        """Setting action to None removes the action."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        # First set an action
        link.action = GoToURIAction("https://example.com")
        assert link.get_property("A") is not None

        # Then remove it
        link.action = None
        assert link.get_property("A") is None

    def test_action_getter_returns_stored_dict(self, document):
        """Getter returns the stored action dict."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        # No action set
        assert link.action is None

        # After setting
        link.action = GoToURIAction("https://example.com")
        stored = link.action
        assert stored == {"S": "URI", "URI": "https://example.com"}

    def test_action_setter_rejects_invalid_dict(self, document):
        """Setter raises ValueError for invalid dict."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        # Missing S key
        with pytest.raises(ValueError, match="S"):
            link.action = {"URI": "https://example.com"}

        # S is not "URI"
        with pytest.raises(ValueError, match="URI"):
            link.action = {"S": "GoTo", "URI": "https://example.com"}

        # Missing URI key
        with pytest.raises(ValueError, match="URI"):
            link.action = {"S": "URI"}

    def test_action_setter_rejects_unsupported_type(self, document):
        """Setter raises TypeError for unsupported types."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        with pytest.raises(TypeError, match="dict"):
            link.action = "not a dict"

        with pytest.raises(TypeError, match="dict"):
            link.action = 123

        with pytest.raises(TypeError, match="dict"):
            link.action = ["list"]

    def test_action_round_trip_through_save_load(self, document, tmp_path):
        """Action is preserved through save and load."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        # LinkAnnotation(page, rect) does not add the annotation to the page.
        # It must be explicitly added via append() or add().
        page.annotations.append(link)

        uri = "https://docs.aspose.com/pdf/python"
        link.action = GoToURIAction(uri)

        # Save
        source = tmp_path / "gotourilink.pdf"
        document.save(source)

        # Reload
        with Document(source) as reopened:
            reopened_page = reopened.pages[1]
            # Get the link annotation (should be the only one added via LinkAnnotation)
            (reopened_link,) = (
                a for a in reopened_page.annotations if a.subtype == "Link"
            )
            stored = reopened_link.get_property("A")
            assert stored == {"S": "URI", "URI": uri}


class TestGoToURIActionInAnnotationsModule:
    """Tests that GoToURIAction is properly exported from annotations module."""

    def test_import_from_annotations(self):
        """GoToURIAction can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import GoToURIAction

        action = GoToURIAction("https://example.com")
        assert action.uri == "https://example.com"

    def test_in_all_exports(self):
        """GoToURIAction is in the module's __all__."""
        import aspose_pdf.annotations as annotations

        assert "GoToURIAction" in annotations.__all__


class TestLinkAnnotationNotAddedBeforeAppend:
    """Test that LinkAnnotation(page, rect) does not add to the page."""

    @pytest.fixture
    def document(self):
        """Create a new Document for testing."""
        with Document() as doc:
            doc.pages.add()
            yield doc

    def test_link_annotation_not_added_before_append(self, document):
        """LinkAnnotation(page, rect) does not add to page; append() does."""
        page = document.pages[1]
        initial_count = len(page.annotations)

        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        # After creating LinkAnnotation, annotation count should not change
        assert len(page.annotations) == initial_count

        # After append, annotation count should increase by 1
        page.annotations.append(link)
        assert len(page.annotations) == initial_count + 1

    def test_link_annotation_tuple_not_added_before_append(self, document):
        """LinkAnnotation(page, rect_tuple) does not add to page; append() does."""
        page = document.pages[1]
        initial_count = len(page.annotations)

        rect = (10, 580, 120, 600)
        link = LinkAnnotation(page, rect)

        # After creating LinkAnnotation, annotation count should not change
        assert len(page.annotations) == initial_count

        # After append, annotation count should increase by 1
        page.annotations.append(link)
        assert len(page.annotations) == initial_count + 1

    def test_link_annotation_properties_set_before_append(self, document):
        """LinkAnnotation properties can be set before append()."""
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        # Set properties before append
        link.color = (0.0, 1.0, 0.0)  # Green
        link.action = GoToURIAction("https://example.com")
        link.contents = "Test link"

        # Properties should be readable
        assert link.color == (0.0, 1.0, 0.0)
        assert link.action == {"S": "URI", "URI": "https://example.com"}
        assert link.contents == "Test link"

        # Add to page
        page.annotations.append(link)

        # Properties should be preserved after adding
        (reopened_link,) = (
            a for a in page.annotations if a.subtype == "Link"
        )
        assert reopened_link.color == (0.0, 1.0, 0.0)
        assert reopened_link.action == {"S": "URI", "URI": "https://example.com"}
        assert reopened_link.contents == "Test link"

    def test_action_subtype_is_name_not_string(self, document, tmp_path):
        """Action subtype /S is written as a PDF name, not a string.

        Per ISO 32000-1 Table 196, the /S (subtype) key in an Action
        dictionary must be a name token (e.g., /URI), not a string token
        (e.g., (URI)). This test verifies the raw PDF output.
        """
        page = document.pages[1]
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)
        page.annotations.append(link)

        uri = "https://docs.aspose.com/pdf/python"
        link.action = GoToURIAction(uri)

        # Save to bytes and check the raw PDF
        stream = io.BytesIO()
        document.save_to_stream(stream)
        pdf_bytes = stream.getvalue()

        # The /S key should have /URI (name) not (URI) (string)
        # Look for the pattern in the raw PDF bytes
        action_name = b"/URI"  # Correct: name format

        # The correct format should have /URI (name)
        assert action_name in pdf_bytes, "Expected /URI (name) in PDF"

        # The wrong format would have (URI) as a string value for /S
        # We need to check that /S is followed by a name, not a string
        # Search for the action dictionary
        # Find the pattern where /S appears before /URI in the action dict
        # Correct: /S /URI (name followed by name)
        # Wrong: /S (URI) (name followed by string)
        action_match = re.search(rb'/S[\x20-\x7f]*?/URI', pdf_bytes)
        if action_match:
            action_part = action_match.group()
            # Check that /URI comes right after /S (meaning it's a name)
            # In correct format: "/S /URI" with no parentheses
            # In wrong format: "/S (URI)" with parentheses
            assert b"(URI)" not in action_part, (
                f"Action subtype /S should be a name token, not a string. "
                f"Found: {action_part!r}"
            )
