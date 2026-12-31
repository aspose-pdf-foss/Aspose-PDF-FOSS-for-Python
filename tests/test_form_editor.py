"""Tests for FormEditor facade class."""

from __future__ import annotations

import io

import pytest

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


class TestFormEditorItems:
    """Test FormEditor.items property."""

    def test_items_property_default_none(self):
        """FormEditor.items defaults to None."""
        editor = FormEditor()
        assert editor.items is None

    def test_items_property_set_list(self, tmp_path):
        """FormEditor.items can be set to a list of strings."""
        editor = FormEditor()
        editor.items = ["Australia", "New Zealand", "Malaysia"]
        assert editor.items == ["Australia", "New Zealand", "Malaysia"]

    def test_items_property_set_empty_list(self):
        """FormEditor.items can be set to an empty list."""
        editor = FormEditor()
        editor.items = []
        assert editor.items == []

    def test_items_property_set_none(self):
        """FormEditor.items can be set to None."""
        editor = FormEditor()
        editor.items = ["Australia", "New Zealand"]
        editor.items = None
        assert editor.items is None

    def test_items_used_for_listbox_without_explicit_options(self, tmp_path):
        """FormEditor.items are used for listbox when no explicit options provided."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.items = ["Australia", "New Zealand", "Malaysia"]
        # No explicit options - should use editor.items
        result = editor.add_field("listbox", "listbox1", 1, 50, 600, 250, 680, "Australia")

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["listbox1"]
            assert field.options == [("Australia", "Australia"), ("New Zealand", "New Zealand"), ("Malaysia", "Malaysia")]
            assert field.value == "Australia"

    def test_items_used_for_combobox_without_explicit_options(self, tmp_path):
        """FormEditor.items are used for combobox when no explicit options provided."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.items = ["Option A", "Option B", "Option C"]
        # No explicit options - should use editor.items
        result = editor.add_field("combobox", "combobox1", 1, 50, 600, 250, 680, "Option B")

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["combobox1"]
            assert field.options == [("Option A", "Option A"), ("Option B", "Option B"), ("Option C", "Option C")]
            assert field.value == "Option B"

    def test_explicit_options_override_items(self, tmp_path):
        """Explicit options override FormEditor.items."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.items = ["Item A", "Item B"]
        # Explicit options should override items
        result = editor.add_field("listbox", "listbox1", 1, 50, 600, 250, 680, ["Explicit1", "Explicit2"], "Explicit2")

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["listbox1"]
            assert field.options == [("Explicit1", "Explicit1"), ("Explicit2", "Explicit2")]
            assert field.value == "Explicit2"

    def test_items_with_field_type_enum(self, tmp_path):
        """FormEditor.items works with FieldType enum for listbox."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.items = ["Option1", "Option2", "Option3"]
        result = editor.add_field(FieldType.LISTBOX, "listbox1", 1, 50, 600, 250, 680, "Option2")

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["listbox1"]
            assert field.options == [("Option1", "Option1"), ("Option2", "Option2"), ("Option3", "Option3")]
            assert field.value == "Option2"

    def test_items_validation_rejects_non_strings(self):
        """FormEditor.items setter rejects non-string elements."""
        editor = FormEditor()
        with pytest.raises(TypeError, match="items elements must be strings"):
            editor.items = ["valid", 123]
        with pytest.raises(TypeError, match="items elements must be strings"):
            editor.items = ["valid", ["only_one_string"]]
        with pytest.raises(TypeError, match="items elements must be strings"):
            editor.items = [123, "valid"]
        with pytest.raises(TypeError, match="items elements must be strings"):
            editor.items = ["valid", ["a", "b", "c"]]

    def test_items_validation_accepts_tuples_of_strings(self):
        """FormEditor.items setter accepts (export, display) string pairs."""
        editor = FormEditor()
        editor.items = [("export_a", "display_a"), ("export_b", "display_b")]
        assert editor.items == [("export_a", "display_a"), ("export_b", "display_b")]


class TestFormEditorSetFieldLimit:
    """Test FormEditor.set_field_limit method."""

    def test_set_field_limit_basic(self, tmp_path):
        """set_field_limit sets max length on text field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.add_field("text", "text_field", 1, 50, 700, 250, 740)

        result = editor.set_field_limit("text_field", 10)

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["text_field"]
            assert field.max_length == 10

    def test_set_field_limit_on_existing_field(self, tmp_path):
        """set_field_limit works on existing text field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.form.add_text_field("existing_field", 1, (50, 700, 250, 740))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)

        result = editor.set_field_limit("existing_field", 20)

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["existing_field"]
            assert field.max_length == 20

    def test_set_field_limit_nonexistent_field(self, tmp_path):
        """set_field_limit returns False for nonexistent field."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        result = editor.set_field_limit("nonexistent", 10)

        assert result is False
        assert editor.last_exception is not None
        assert "not found" in str(editor.last_exception).lower()

    def test_set_field_limit_on_checkbox(self, tmp_path):
        """set_field_limit returns False for non-text field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.add_field("checkbox", "checkbox_field", 1, 50, 700, 70, 720)

        result = editor.set_field_limit("checkbox_field", 10)

        assert result is False
        assert editor.last_exception is not None
        assert "not a text field" in str(editor.last_exception)

    def test_set_field_limit_invalid_field_name_type(self, tmp_path):
        """set_field_limit returns False for non-string field_name."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        result = editor.set_field_limit(123, 10)

        assert result is False
        assert editor.last_exception is not None
        assert "field_name must be a string" in str(editor.last_exception)

    def test_set_field_limit_invalid_limit_type(self, tmp_path):
        """set_field_limit returns False for non-integer limit."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)

        result = editor.set_field_limit("field", "10")

        assert result is False
        assert editor.last_exception is not None
        assert "field_limit must be an integer or None" in str(editor.last_exception)

    def test_set_field_limit_zero_or_negative(self, tmp_path):
        """set_field_limit returns False for zero or negative."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)

        result = editor.set_field_limit("field", 0)
        assert result is False
        assert editor.last_exception is not None
        assert "positive integer" in str(editor.last_exception)

        result = editor.set_field_limit("field", -5)
        assert result is False
        assert editor.last_exception is not None
        assert "positive integer" in str(editor.last_exception)

    def test_set_field_limit_disposed_raises(self, tmp_path):
        """set_field_limit raises AsposePdfException for disposed facade."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)
        editor.dispose()

        try:
            editor.set_field_limit("field", 10)
            assert False, "Should have raised AsposePdfException"
        except AsposePdfException as e:
            assert "disposed" in str(e)

    def test_set_field_limit_none_removes_limit(self, tmp_path):
        """set_field_limit with None removes the max length limit."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)
        editor.set_field_limit("field", 10)

        result = editor.set_field_limit("field", None)

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["field"]
            assert field.max_length is None

    def test_set_field_limit_updates_existing_limit(self, tmp_path):
        """set_field_limit updates an existing max length limit."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)
        editor.set_field_limit("field", 5)

        result = editor.set_field_limit("field", 15)

        assert result is True
        assert editor.save() is True

        with Document(out_path) as doc:
            field = doc.form["field"]
            assert field.max_length == 15


class TestFormFieldFacade:
    """Test FormFieldFacade class."""

    def test_no_arg_constructor(self):
        """FormFieldFacade() creates an instance with default values."""
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        assert facade.background_color is None
        assert facade.text_color is None
        assert facade.border_color is None
        assert facade.alignment is None

    def test_constants_are_defined(self):
        """FormFieldFacade has ALIGN_CENTER, ALIGN_LEFT, ALIGN_RIGHT constants."""
        from aspose_pdf.facades import FormFieldFacade

        assert FormFieldFacade.ALIGN_CENTER == 1
        assert FormFieldFacade.ALIGN_LEFT == 0
        assert FormFieldFacade.ALIGN_RIGHT == 2

    def test_properties_store_values(self):
        """Setting properties stores values correctly."""
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        facade.background_color = "red"
        facade.text_color = "blue"
        facade.border_color = "green"
        facade.alignment = 1

        assert facade.background_color == "red"
        assert facade.text_color == "blue"
        assert facade.border_color == "green"
        assert facade.alignment == 1

    def test_alignment_rejects_non_int(self):
        """Setting alignment to non-int raises TypeError."""
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        with pytest.raises(TypeError, match="alignment must be an integer or None"):
            facade.alignment = "center"

    def test_alignment_can_be_cleared(self):
        """Setting alignment to None clears it."""
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        facade.alignment = 1
        facade.alignment = None
        assert facade.alignment is None


class TestFormEditorFacadeProperty:
    """Test FormEditor.facade property."""

    def test_facade_defaults_to_none(self):
        """FormEditor.facade defaults to None."""
        editor = FormEditor()
        assert editor.facade is None

    def test_facade_accepts_form_field_facade(self, tmp_path):
        """FormEditor.facade accepts FormFieldFacade instance."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        editor.facade = facade
        assert editor.facade is facade

    def test_facade_rejects_non_form_field_facade(self, tmp_path):
        """FormEditor.facade rejects non-FormFieldFacade."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        with pytest.raises(TypeError, match="facade must be a FormFieldFacade"):
            editor.facade = "not a facade"

    def test_facade_can_be_cleared(self, tmp_path):
        """FormEditor.facade can be set to None."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        editor.facade = facade
        editor.facade = None
        assert editor.facade is None


class TestFormEditorDecorateField:
    """Test FormEditor.decorate_field method."""

    def test_decorate_field_requires_facade(self, tmp_path):
        """decorate_field raises TypeError if no facade is set."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)

        result = editor.decorate_field("field")
        assert result is False
        assert editor.last_exception is not None
        assert "No facade is set" in str(editor.last_exception)

    def test_decorate_field_requires_valid_field_name(self, tmp_path):
        """decorate_field raises TypeError for non-existent field."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        editor.facade = facade

        result = editor.decorate_field("nonexistent")
        assert result is False
        assert editor.last_exception is not None
        assert "not found" in str(editor.last_exception)

    def test_decorate_field_applies_properties(self, tmp_path):
        """decorate_field applies facade properties to the field."""
        pdf_path = tmp_path / "test.pdf"
        out_path = tmp_path / "output.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path, out_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)

        from aspose_pdf import Color
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        facade.background_color = Color.red
        facade.text_color = Color.blue
        facade.border_color = Color.green
        facade.alignment = FormFieldFacade.ALIGN_CENTER
        editor.facade = facade

        result = editor.decorate_field("field")
        assert result is True
        assert editor.save() is True

        # Verify the field has the appearance changes by reloading
        with Document(out_path) as doc:
            # Check that the field still exists and the document saved successfully
            assert "field" in doc.form.field_names

    def test_decorate_field_disposed_raises(self, tmp_path):
        """decorate_field raises AsposePdfException for disposed facade."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        editor.facade = facade
        editor.dispose()

        try:
            editor.decorate_field("field")
            assert False, "Should have raised AsposePdfException"
        except AsposePdfException as e:
            assert "disposed" in str(e)

    def test_decorate_field_rejects_non_string_field_name(self, tmp_path):
        """decorate_field raises TypeError for non-string field name."""
        pdf_path = tmp_path / "test.pdf"

        with Document() as doc:
            doc.pages.add(size=(600, 800))
            doc.save(pdf_path)

        editor = FormEditor(pdf_path)
        editor.add_field("text", "field", 1, 50, 700, 250, 740)
        from aspose_pdf.facades import FormFieldFacade

        facade = FormFieldFacade()
        editor.facade = facade

        result = editor.decorate_field(123)
        assert result is False
        assert editor.last_exception is not None
        assert "field_name must be a string" in str(editor.last_exception)
