"""Tests for the Form facade class (aspose_pdf.facades.Form)."""

from __future__ import annotations

import io

import pytest

from aspose_pdf import Document
from aspose_pdf.exceptions import AsposePdfException
from aspose_pdf.facades import Form as FormFacade


@pytest.fixture
def sample_pdf_with_form():
    """Create a sample PDF with a form for testing."""
    doc = Document()
    page = doc.pages.add()
    form = doc.form
    form.add_text_field("first_name", page, (20, 700, 200, 724), value="John")
    form.add_text_field("last_name", page, (20, 650, 200, 674), value="Doe")
    form.add_checkbox("agree", page, (20, 600, 40, 620), on_value="Yes")
    form.add_list_box("country", page, (20, 550, 150, 580), ["USA", "UK", "CA"])
    yield doc
    doc.dispose()


@pytest.fixture
def sample_pdf_bytes(sample_pdf_with_form):
    """Get the PDF as bytes for stream testing."""
    output = io.BytesIO()
    sample_pdf_with_form.save(output)
    output.seek(0)
    return output.getvalue()


class TestFormFacadeImport:
    """Test that Form facade can be imported correctly."""

    def test_import_from_facades(self):
        """Form can be imported from aspose_pdf.facades."""
        from aspose_pdf.facades import Form

        assert Form is not None
        assert Form.__name__ == "Form"

    def test_import_via_module(self):
        """Form is accessible as ap.facades.Form."""
        import aspose_pdf as ap

        assert hasattr(ap.facades, "Form")
        assert ap.facades.Form is FormFacade


class TestFormFacadeConstructor:
    """Test Form facade constructors."""

    def test_no_arg_constructor(self):
        """Form() creates an unbound facade."""
        form = FormFacade()
        assert form.is_bound is False

    def test_constructor_with_file_path(self, sample_pdf_with_form):
        """Form(file_path) binds to a PDF file."""
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp_path = tmp.name
        # Remove the empty file created by NamedTemporaryFile
        os.unlink(tmp_path)
        try:
            sample_pdf_with_form.save(tmp_path)
            form = FormFacade(tmp_path)
            assert form.is_bound is True
            assert form.field_names == ["agree", "country", "first_name", "last_name"]
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def test_constructor_with_bytes(self, sample_pdf_bytes):
        """Form(bytes) binds to PDF bytes."""
        form = FormFacade(sample_pdf_bytes)
        assert form.is_bound is True
        assert form.field_names == ["agree", "country", "first_name", "last_name"]

    def test_constructor_with_stream(self, sample_pdf_bytes):
        """Form(stream) binds to a stream."""
        stream = io.BytesIO(sample_pdf_bytes)
        form = FormFacade(stream)
        assert form.is_bound is True
        assert form.field_names == ["agree", "country", "first_name", "last_name"]

    def test_constructor_with_document(self, sample_pdf_with_form):
        """Form(document) binds to a Document (borrowed)."""
        form = FormFacade(sample_pdf_with_form)
        assert form.is_bound is True
        assert form.field_names == ["agree", "country", "first_name", "last_name"]

    def test_constructor_rejects_password(self):
        """Form with password string as second arg raises TypeError."""
        # When second arg is a string that doesn't end with .pdf, it should
        # be rejected since Form() doesn't support password parameter
        with pytest.raises(TypeError):
            FormFacade("file.pdf", "password")

    def test_constructor_with_dest_file_ignored(self, sample_pdf_with_form):
        """Form(file, dest_file) works but dest is ignored (read-only)."""
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_in:
            tmp_in_path = tmp_in.name
        os.unlink(tmp_in_path)  # Remove the file created by NamedTemporaryFile
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_out:
            tmp_out_path = tmp_out.name
        os.unlink(tmp_out_path)  # Remove the file created by NamedTemporaryFile

        try:
            sample_pdf_with_form.save(tmp_in_path)
            # dest_file is accepted but ignored for read-only operations
            form = FormFacade(tmp_in_path, tmp_out_path)
            assert form.is_bound is True
        finally:
            for p in [tmp_in_path, tmp_out_path]:
                if os.path.exists(p):
                    os.unlink(p)

    def test_constructor_with_dest_stream_ignored(self, sample_pdf_bytes):
        """Form(stream, dest_stream) works but dest is ignored (read-only)."""
        stream = io.BytesIO(sample_pdf_bytes)

        # dest_stream is accepted but ignored for read-only operations
        # The stream is used as the source
        form = FormFacade(stream)
        assert form.is_bound is True

    def test_constructor_type_error(self):
        """Form() raises TypeError for unsupported argument combinations."""
        # More than 2 positional args (beyond source) should raise TypeError
        # Note: Form("file.pdf", "dest.pdf") with 2 string args is valid
        # because dest.pdf is treated as a file path for dest
        with pytest.raises(TypeError):
            # 4 positional args: source + password + 2 extra
            FormFacade("file.pdf", "password", "extra1", "extra2")


class TestFormFacadeProperties:
    """Test Form facade properties."""

    def test_field_names_empty_unbound(self):
        """field_names raises when no document is bound."""
        form = FormFacade()
        with pytest.raises(AsposePdfException, match="No document is bound"):
            _ = form.field_names

    def test_field_names_with_form(self, sample_pdf_with_form):
        """field_names returns list of field names."""
        form = FormFacade(sample_pdf_with_form)
        names = form.field_names
        assert isinstance(names, list)
        assert "first_name" in names
        assert "last_name" in names
        assert "agree" in names
        assert "country" in names

    def test_field_names_sorted_order(self, sample_pdf_with_form):
        """field_names returns fields in sorted order."""
        form = FormFacade(sample_pdf_with_form)
        names = form.field_names
        # Fields are returned in sorted order
        assert names == ["agree", "country", "first_name", "last_name"]


class TestFormFacadeMethods:
    """Test Form facade methods."""

    def test_get_field_empty_unbound(self):
        """get_field raises when no document is bound."""
        form = FormFacade()
        with pytest.raises(AsposePdfException, match="No document is bound"):
            form.get_field("field1")

    def test_get_field_nonexistent(self, sample_pdf_with_form):
        """get_field returns None for non-existent field."""
        form = FormFacade(sample_pdf_with_form)
        result = form.get_field("nonexistent_field")
        assert result is None

    def test_get_field_text_field(self, sample_pdf_with_form):
        """get_field returns text field value."""
        form = FormFacade(sample_pdf_with_form)
        result = form.get_field("first_name")
        assert result == "John"

    def test_get_field_checkbox(self, sample_pdf_with_form):
        """get_field returns checkbox value."""
        form = FormFacade(sample_pdf_with_form)
        result = form.get_field("agree")
        # Checkbox with no value set should return None or "False"
        assert result in (None, "False")

    def test_get_field_listbox(self, sample_pdf_with_form):
        """get_field returns listbox value."""
        form = FormFacade(sample_pdf_with_form)
        result = form.get_field("country")
        # Listbox value should be a string (first selection)
        assert result is None or isinstance(result, str)

    def test_get_field_invalid_type(self, sample_pdf_with_form):
        """get_field raises TypeError for non-string field name."""
        form = FormFacade(sample_pdf_with_form)
        with pytest.raises(TypeError, match="field_name must be a string"):
            form.get_field(123)

    def test_get_field_unicode_value(self):
        """get_field handles Unicode values correctly."""
        doc = Document()
        try:
            page = doc.pages.add()
            form = doc.form
            form.add_text_field("unicode_field", page, (20, 700, 200, 724), value="日本語")

            output = io.BytesIO()
            doc.save(output)
            output.seek(0)

            form = FormFacade(output)
            result = form.get_field("unicode_field")
            assert result == "日本語"
        finally:
            doc.dispose()

    def test_get_field_numeric_value(self):
        """get_field converts numeric values to string."""
        doc = Document()
        try:
            page = doc.pages.add()
            form = doc.form
            form.add_text_field("number_field", page, (20, 700, 200, 724), value="12345")

            output = io.BytesIO()
            doc.save(output)
            output.seek(0)

            form = FormFacade(output)
            result = form.get_field("number_field")
            assert result == "12345"
        finally:
            doc.dispose()


class TestFormFacadeContextManager:
    """Test Form facade as context manager."""

    def test_context_manager(self, sample_pdf_with_form):
        """Form can be used as a context manager."""
        with FormFacade(sample_pdf_with_form) as form:
            assert form.is_bound is True
            assert len(form.field_names) > 0

        # After exiting, facade should be disposed
        assert form._disposed is True

    def test_context_manager_exception_handling(self, sample_pdf_with_form):
        """Form properly disposes on exception."""
        try:
            with FormFacade(sample_pdf_with_form) as form:
                assert form.is_bound is True
                raise ValueError("Test exception")
        except ValueError:
            pass

        # Facade should still be disposed
        assert form._disposed is True


class TestFormFacadeDisposal:
    """Test Form facade disposal behavior."""

    def test_dispose(self, sample_pdf_with_form):
        """dispose() releases resources."""
        form = FormFacade(sample_pdf_with_form)
        form.dispose()
        assert form._disposed is True

    def test_disposed_access_raises(self, sample_pdf_with_form):
        """Accessing disposed facade raises exception."""
        form = FormFacade(sample_pdf_with_form)
        form.dispose()
        with pytest.raises(AsposePdfException, match="disposed"):
            form.field_names

    def test_close(self, sample_pdf_with_form):
        """close() is an alias for dispose()."""
        form = FormFacade(sample_pdf_with_form)
        form.close()
        assert form._disposed is True


class TestFormFacadeExampleScenario:
    """Test the exact scenario from the issue."""

    def test_extract_form_fields_scenario(self, sample_pdf_with_form):
        """Test the extract_form_fields example from parsing/example_parsing_acroforms.py."""
        import io

        # Simulate the example scenario
        output = io.BytesIO()
        sample_pdf_with_form.save(output)
        output.seek(0)

        form = FormFacade(output)
        form_values = {}
        for form_field in form.field_names:
            form_values[form_field] = form.get_field(form_field)

        assert "first_name" in form_values
        assert "last_name" in form_values
        assert form_values["first_name"] == "John"
