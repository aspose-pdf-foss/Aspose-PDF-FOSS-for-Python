"""Tests for GoToURIAction class and LinkAnnotation.action property."""

from __future__ import annotations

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

        uri = "https://docs.aspose.com/pdf/python"
        link.action = GoToURIAction(uri)

        # Add the annotation to the page before saving
        page.annotations.append(link)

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


class TestLinkAnnotationNotDuplicate:
    """Test that LinkAnnotation does not add annotations twice to page.annotations."""

    @pytest.fixture
    def document(self):
        """Create a new Document for testing."""
        with Document() as doc:
            doc.pages.add()
            yield doc

    def test_link_annotation_not_added_twice(self, document):
        """LinkAnnotation constructor does not add annotation to page, append adds once."""
        page = document.pages[1]
        initial_count = len(page.annotations)

        # Create a link annotation - should NOT add to page
        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(page, rect)

        # After constructor, count should be unchanged
        assert len(page.annotations) == initial_count

        # The annotation should have _index=None (not added yet)
        assert link._index is None

        # Set action before adding to page (should work with pending data)
        link.action = GoToURIAction("https://docs.aspose.com/pdf/python")
        assert link.get_property("A") == {"S": "URI", "URI": "https://docs.aspose.com/pdf/python"}

        # Add to page via append
        page.annotations.append(link)

        # After append, count should be one more
        assert len(page.annotations) == initial_count + 1

        # Verify the annotation can be read back
        (retrieved_link,) = (a for a in page.annotations if a.subtype == "Link")
        assert retrieved_link.get_property("A") == {"S": "URI", "URI": "https://docs.aspose.com/pdf/python"}

    def test_link_annotation_tuple_rect_not_added_twice(self, document):
        """LinkAnnotation with tuple rect also does not add annotation to page."""
        page = document.pages[1]
        initial_count = len(page.annotations)

        # Create a link annotation with tuple rect - should NOT add to page
        link = LinkAnnotation(page, (10, 580, 120, 600))

        # After constructor, count should be unchanged
        assert len(page.annotations) == initial_count

        # The annotation should have _index=None (not added yet)
        assert link._index is None

        # Add to page via append
        page.annotations.append(link)

        # After append, count should be one more
        assert len(page.annotations) == initial_count + 1
