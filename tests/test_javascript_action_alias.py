"""Tests for JavascriptAction alias compatibility with Aspose.PDF for .NET.

The class JavaScriptAction (with uppercase 'S') is the FOSS library's name,
but Aspose.PDF for Python via .NET uses JavascriptAction (with lowercase 's').
This test module verifies that the alias works correctly.
"""

import pytest


class TestJavascriptActionAlias:
    """Test that JavascriptAction is an alias to JavaScriptAction."""

    def test_import_from_annotations(self):
        """JavascriptAction can be imported from aspose_pdf.annotations."""
        from aspose_pdf.annotations import JavascriptAction

        action = JavascriptAction("app.alert('test')")
        assert action.script == "app.alert('test')"

    def test_import_from_interactive(self):
        """JavaScriptAction can be imported from aspose_pdf.interactive."""
        from aspose_pdf.interactive import JavaScriptAction

        action = JavaScriptAction("app.alert('test')")
        assert action.script == "app.alert('test')"

    def test_same_class_object(self):
        """JavascriptAction and JavaScriptAction refer to the same class."""
        from aspose_pdf.annotations import JavascriptAction
        from aspose_pdf.interactive import JavaScriptAction

        assert JavascriptAction is JavaScriptAction

    def test_in_all_exports(self):
        """JavascriptAction is in the annotations module's __all__."""
        import aspose_pdf.annotations as annotations

        assert "JavascriptAction" in annotations.__all__
        assert "JavaScriptAction" in annotations.__all__

    def test_import_from_main_package(self):
        """JavascriptAction can be imported from aspose_pdf."""
        from aspose_pdf import JavascriptAction

        action = JavascriptAction("app.alert('test')")
        assert action.script == "app.alert('test')"

    def test_in_main_package_all(self):
        """JavascriptAction is in the main package's __all__."""
        import aspose_pdf

        assert "JavascriptAction" in aspose_pdf.__all__
        assert "JavaScriptAction" in aspose_pdf.__all__

    def test_instance_creation_via_alias(self):
        """Create instance via JavascriptAction alias."""
        from aspose_pdf.annotations import JavascriptAction

        script = "var year=2017; var month=5; today = new Date();"
        action = JavascriptAction(script)
        assert action.script == script

    def test_spec_method_via_alias(self):
        """_spec() method works via JavascriptAction alias."""
        from aspose_pdf.annotations import JavascriptAction

        action = JavascriptAction("app.alert('hello')")
        spec = action._spec()
        assert spec == {"S": "JavaScript", "JS": "app.alert('hello')"}


class TestJavascriptActionUsage:
    """Test using JavascriptAction in common scenarios."""

    def test_in_link_annotation(self, document_with_page):
        """JavascriptAction works when set as link action."""
        from aspose_pdf.annotations import JavascriptAction, LinkAnnotation
        from aspose_pdf.geometry import Rectangle

        rect = Rectangle(10, 580, 120, 600, True)
        link = LinkAnnotation(document_with_page, rect)

        action = JavascriptAction("app.alert('clicked')")
        link.action = action

        document_with_page.pages[1].annotations.append(link)

        # Verify the action is stored correctly
        stored_link = document_with_page.pages[1].annotations[0]
        stored_action = stored_link.action
        assert stored_action == {"S": "JavaScript", "JS": "app.alert('clicked')"}

    def test_as_open_action(self, document_with_page):
        """JavascriptAction works as document open action."""
        from aspose_pdf.annotations import JavascriptAction
        from aspose_pdf.interactive import JavaScriptAction

        script = JavascriptAction("app.alert('opened')")
        document_with_page.open_action = script

        # Verify the action is stored correctly - open_action returns an Action object
        assert isinstance(document_with_page.open_action, JavaScriptAction)
        assert document_with_page.open_action.script == "app.alert('opened')"


@pytest.fixture
def document_with_page():
    """Create a new Document with one page for testing."""
    from aspose_pdf import Document

    doc = Document()
    doc.pages.add()
    yield doc
    doc.dispose()
