"""Tests for FormEditor facade class."""

from __future__ import annotations

import io

from aspose_pdf import Document
from aspose_pdf.exceptions import AsposePdfException
from aspose_pdf.facades import FieldType, FormEditor


class TestFormEditorConstruction:
    """Test FormEditor constructor overloads."""

    def test_constructor_no_args(self):
        """FormEditor() creates an unbound instance."""
        editor = FormEditor()
        assert editor.is_bound is False

    def test_constructor_with_file_path(self, tmp_path):
        """FormEditor(file_path) binds to the file."""
        pdf_path = tmp_path / "test.pdf"
        # Create a minimal PDF file
        with Document() as doc:
            doc.pages.add()
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, str(tmp_path / "output.pdf"))
        assert editor.is_bound is True

    def test_constructor_with_bytes(self):
        """FormEditor(bytes) binds to the bytes."""
        buffer = io.BytesIO()
        with Document() as doc:
            doc.pages.add()
            doc.save(buffer)

        editor = FormEditor(buffer.getvalue())
        assert editor.is_bound is True

    def test_constructor_with_stream(self):
        """FormEditor(stream) binds to the stream."""
        buffer = io.BytesIO()
        with Document() as doc:
            doc.pages.add()
            doc.save(buffer)
        buffer.seek(0)

        editor = FormEditor(buffer)
        assert editor.is_bound is True

    def test_constructor_with_document(self):
        """FormEditor(document) binds to the document (borrowed)."""
        with Document() as doc:
            doc.pages.add()
            editor = FormEditor(doc)
            assert editor.is_bound is True
            # Document should not be disposed when editor is
            assert doc.pages is not None

    def test_constructor_dest_file_path(self, tmp_path):
        """FormEditor(source, dest_file) accepts destination file path."""
        pdf_path = tmp_path / "test.pdf"
        with Document() as doc:
            doc.pages.add()
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, str(tmp_path / "output.pdf"))
        assert editor.is_bound is True

    def test_constructor_dest_stream(self):
        """FormEditor(source, dest_stream) accepts destination stream."""
        buffer = io.BytesIO()
        with Document() as doc:
            doc.pages.add()
            doc.save(buffer)
        buffer.seek(0)

        out_buffer = io.BytesIO()
        editor = FormEditor(buffer, out_buffer)
        assert editor.is_bound is True

    def test_bind_pdf_after_construction(self, tmp_path):
        """bind_pdf() works after no-arg constructor."""
        pdf_path = tmp_path / "test.pdf"
        with Document() as doc:
            doc.pages.add()
            doc.save(pdf_path)

        editor = FormEditor()
        assert editor.is_bound is False
        editor.bind_pdf(pdf_path)
        assert editor.is_bound is True

    def test_bind_pdf_with_password(self, tmp_path):
        """bind_pdf() accepts password parameter."""
        pdf_path = tmp_path / "test.pdf"
        with Document() as doc:
            doc.pages.add()
            doc.save(pdf_path)

        editor = FormEditor()
        editor.bind_pdf(pdf_path, password=None)
        assert editor.is_bound is True


class TestFormEditorAddField:
    """Test FormEditor.add_field method."""

    def test_add_text_field_basic(self, tmp_path):
        """add_field can add a text field with basic signature."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        result = editor.add_field("text", "text_field", 1, 50, 700, 250, 740)

        assert result is True
        assert editor.save() is True

        # Verify the field was added
        with Document(out_path) as doc:
            assert "text_field" in doc.form.field_names

    def test_add_text_field_with_init_value(self, tmp_path):
        """add_field can add a text field with initial value."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        result = editor.add_field("text", "text_field", 1, 50, 700, 250, 740, "Initial Value")

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["text_field"]
            assert field.value == "Initial Value"

    def test_add_checkbox_field(self, tmp_path):
        """add_field can add a checkbox field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        result = editor.add_field("checkbox", "checkbox_field", 1, 50, 700, 70, 720)

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "checkbox_field" in doc.form.field_names

    def test_add_checkbox_field_with_init_value(self, tmp_path):
        """add_field can add a checkbox field with initial value."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        result = editor.add_field("checkbox", "checkbox_field", 1, 50, 700, 70, 720, True)

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["checkbox_field"]
            assert field.value is True

    def test_add_listbox_field(self, tmp_path):
        """add_field can add a listbox field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # Listbox needs at least one option
        result = editor.add_field("listbox", "listbox_field", 1, 50, 600, 250, 680, "Option 1")

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "listbox_field" in doc.form.field_names

    def test_add_combobox_field(self, tmp_path):
        """add_field can add a combobox field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # Combobox needs at least one option
        result = editor.add_field("combobox", "combobox_field", 1, 50, 600, 250, 680, "Option 1")

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "combobox_field" in doc.form.field_names

    def test_add_pushbutton_field(self, tmp_path):
        """add_field can add a pushbutton field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        result = editor.add_field("pushbutton", "pushbutton_field", 1, 50, 550, 150, 580)

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "pushbutton_field" in doc.form.field_names

    def test_add_signature_field(self, tmp_path):
        """add_field can add a signature field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        result = editor.add_field("signature", "signature_field", 1, 50, 100, 250, 180)

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "signature_field" in doc.form.field_names

    def test_add_field_invalid_type(self, tmp_path):
        """add_field returns False for unknown field type."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        result = editor.add_field("invalid_type", "field", 1, 50, 700, 250, 740)

        assert result is False
        assert editor.last_exception is not None
        assert "Unknown field type" in str(editor.last_exception)

    def test_add_field_wrong_number_of_args(self, tmp_path):
        """add_field returns False for wrong number of arguments."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        # Too few args
        result = editor.add_field("text", "field", 1, 50, 700)

        assert result is False
        assert editor.last_exception is not None
        assert "takes 6-8 arguments" in str(editor.last_exception)

    def test_add_field_disposed_raises(self, tmp_path):
        """add_field raises AsposePdfException for disposed facade."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        editor.dispose()
        # Note: disposed check is in _ensure_not_disposed which raises
        # not captured by the try/except in add_field since it's called before
        try:
            editor.add_field("text", "field", 1, 50, 700, 250, 740)
            assert False, "Should have raised AsposePdfException"
        except AsposePdfException as e:
            assert "disposed" in str(e)

    def test_add_field_no_document_bound(self, tmp_path):
        """add_field raises AsposePdfException when no document is bound."""
        editor = FormEditor()
        try:
            editor.add_field("text", "field", 1, 50, 700, 250, 740)
            assert False, "Should have raised AsposePdfException"
        except AsposePdfException as e:
            assert "No document is bound" in str(e)

    def test_add_listbox_with_options_net_signature(self, tmp_path):
        """add_field can add a listbox with options using NET signature (7 args with options)."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # NET signature: field_type, field_name, init_value, page_num, llx, lly, urx, ury, options
        # That's 9 args total, 7 after field_type, field_name
        result = editor.add_field(
            "listbox", "lb", "B", 1, 50, 600, 250, 680, ["A", "B", "C"]
        )

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "lb" in doc.form.field_names
            field = doc.form["lb"]
            assert field.options == [("A", "A"), ("B", "B"), ("C", "C")]
            assert field.value == "B"

    def test_add_listbox_with_options_traditional_signature(self, tmp_path):
        """add_field can add a listbox with options using traditional signature."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # Traditional signature: field_type, field_name, page_num, llx, lly, urx, ury, options, init_value
        # That's 9 args total, 7 after field_type, field_name
        result = editor.add_field(
            "listbox", "lb", 1, 50, 600, 250, 680, ["X", "Y", "Z"], "Y"
        )

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "lb" in doc.form.field_names
            field = doc.form["lb"]
            assert field.options == [("X", "X"), ("Y", "Y"), ("Z", "Z")]
            assert field.value == "Y"

    def test_add_combobox_with_options_net_signature(self, tmp_path):
        """add_field can add a combobox with options using NET signature."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # NET signature: field_type, field_name, init_value, page_num, llx, lly, urx, ury, options
        result = editor.add_field(
            "combobox", "cb", "Option2", 1, 50, 600, 250, 680, ["Option1", "Option2", "Option3"]
        )

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "cb" in doc.form.field_names
            field = doc.form["cb"]
            assert field.options == [("Option1", "Option1"), ("Option2", "Option2"), ("Option3", "Option3")]
            assert field.value == "Option2"

    def test_add_combobox_with_options_traditional_signature(self, tmp_path):
        """add_field can add a combobox with options using traditional signature."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # Traditional signature: field_type, field_name, page_num, llx, lly, urx, ury, options, init_value
        result = editor.add_field(
            "combobox", "cb", 1, 50, 600, 250, 680, ["A", "B", "C"], "B"
        )

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "cb" in doc.form.field_names
            field = doc.form["cb"]
            assert field.options == [("A", "A"), ("B", "B"), ("C", "C")]
            assert field.value == "B"

    def test_add_listbox_with_options_no_init_value(self, tmp_path):
        """add_field can add a listbox with options but no init_value (6 args, traditional signature)."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # Traditional signature with options but no init_value: page_num, llx, lly, urx, ury, options
        # That's 6 args after field_type, field_name (8 total)
        result = editor.add_field("listbox", "lb", 1, 50, 600, 250, 680, ["A", "B", "C"])

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "lb" in doc.form.field_names
            field = doc.form["lb"]
            assert field.options == [("A", "A"), ("B", "B"), ("C", "C")]
            assert field.value is None

    def test_add_combobox_with_options_no_init_value(self, tmp_path):
        """add_field can add a combobox with options but no init_value (6 args, traditional signature)."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # Traditional signature with options but no init_value: page_num, llx, lly, urx, ury, options
        result = editor.add_field("combobox", "cb", 1, 50, 600, 250, 680, ["Option1", "Option2"])

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            assert "cb" in doc.form.field_names
            field = doc.form["cb"]
            assert field.options == [("Option1", "Option1"), ("Option2", "Option2")]
            assert field.value is None

    def test_add_text_field_with_field_type_enum_net_signature(self, tmp_path):
        """add_field can add a text field using FieldType enum with NET signature."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # NET signature: field_type, field_name, init_value, page_num, llx, lly, urx, ury
        # Using FieldType.text (lowercase enum attribute for .NET compatibility)
        result = editor.add_field(
            FieldType.text, "field", "Initial", 1, 50, 700, 250, 740
        )

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["field"]
            assert field.value == "Initial"

    def test_add_checkbox_field_with_field_type_enum(self, tmp_path):
        """add_field can add a checkbox field using FieldType enum."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        # Using FieldType.checkbox (lowercase enum attribute for .NET compatibility)
        result = editor.add_field(
            FieldType.checkbox, "checkbox", True, 1, 50, 700, 70, 720
        )

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["checkbox"]
            assert field.value is True


class TestFormEditorSave:
    """Test FormEditor.save method."""

    def test_save_with_destination(self, tmp_path):
        """save(dest) writes to the specified destination."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)
        result = editor.save(out_path)

        assert result is True
        assert out_path.exists()

    def test_save_no_document_bound(self, tmp_path):
        """save() returns False when no document is bound."""
        editor = FormEditor()
        result = editor.save("output.pdf")

        assert result is False
        assert editor.last_exception is not None
        assert "No document is bound" in str(editor.last_exception)


class TestFormEditorContextManager:
    """Test FormEditor as context manager."""

    def test_context_manager(self, tmp_path):
        """FormEditor works as context manager."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        with FormEditor(pdf_path) as editor:
            assert editor.is_bound is True
            editor.add_field("text", "field", 1, 50, 700, 250, 740)

        # After exiting context, editor should be disposed
        assert editor._disposed is True
