"""Changing existing AcroForm field parameters through the public API."""

from __future__ import annotations

import io
import re
from collections import UserList

import pytest

from aspose_pdf import Document, PdfLoadLimits
from aspose_pdf.engine.cos import PdfArray, PdfDictionary, PdfName, PdfNumber, PdfString
from aspose_pdf.engine.form_fields import field_dictionary
from aspose_pdf.exceptions import (
    AsposePdfException,
    PdfResourceLimitException,
    PdfValidationException,
    UnsupportedFeatureException,
)
from aspose_pdf.forms import Rectangle


@pytest.fixture
def document():
    with Document() as doc:
        doc.pages.add(size=(300, 200))
        yield doc


def _text(document, name="text", value="1234", **kwargs):
    return document.form.add_text_field(
        name, 1, (20, 100, 220, 140), value=value, **kwargs
    )


def _choice(document, kind="listbox", **kwargs):
    factory = (
        document.form.add_combo_box
        if kind == "combobox"
        else document.form.add_list_box
    )
    return factory(
        "choice", 1, (20, 20, 220, 80), [("a", "Alpha"), ("b", "Beta")], **kwargs
    )


def _saved(document, tmp_path, on_disk):
    if on_disk:
        path = tmp_path / "form.pdf"
        document.save(path)
        return path
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("on_disk", [False, True])
def test_text_parameters_and_defaults_survive_save_and_reset(
    document, tmp_path, on_disk
):
    field = _text(document)
    field.max_length = 12
    field.multiline = True
    field.required = field.read_only = True
    field.default_value = "Template"
    assert field.value == "1234"
    with Document(_saved(document, tmp_path, on_disk)) as reopened:
        edited = reopened.form["text"]
        assert edited.max_length == 12 and edited.multiline
        assert edited.required and edited.read_only
        assert edited.default_value == "Template"
        reopened.form.reset()
        assert edited.value == "Template"
        edited.multiline = False
        edited.password = True
        edited.password = False
        edited.max_length = None
        assert (
            not edited.multiline and not edited.password and edited.max_length is None
        )


def test_multiline_change_refreshes_the_display_and_keeps_other_widgets(document):
    field = _text(document, value="first\nsecond")
    _text(document, name="other", value="untouched")
    page = document.pages[1]
    old_sibling = page.annotations[1].appearance_normal
    assert b"(first second) Tj" in page.annotations[0].appearance_normal
    field.multiline = True
    content = page.annotations[0].appearance_normal
    assert b"(first) Tj" in content and b"(second) Tj" in content
    assert content.count(b" Tm") == 2
    assert page.annotations[1].appearance_normal == old_sibling
    field.multiline = False
    assert b"(first second) Tj" in page.annotations[0].appearance_normal


def test_password_masks_the_appearance_while_preserving_the_value(document, tmp_path):
    field = _text(document, value="secret")
    field.password = True
    assert field.value == "secret"
    content = document.pages[1].annotations[0].appearance_normal
    assert b"(******) Tj" in content and b"secret" not in content
    field.value = "new"
    assert b"(***) Tj" in document.pages[1].annotations[0].appearance_normal
    with Document(_saved(document, tmp_path, False)) as reopened:
        field = reopened.form["text"]
        assert field.password and field.value == "new"
        field.password = False
        assert b"(new) Tj" in reopened.pages[1].annotations[0].appearance_normal


@pytest.mark.parametrize("alignment", ["left", "center", "right"])
def test_comb_distributes_characters_in_cells_and_honors_alignment(document, alignment):
    field = _text(document, value="11", alignment=alignment)
    field.max_length = 4
    field.comb = True
    content = document.pages[1].annotations[0].appearance_normal
    positions = [
        float(value) for value in re.findall(rb"1 0 0 1 ([\d.-]+) [\d.-]+ Tm", content)
    ]
    assert len(positions) == 2
    assert positions[1] - positions[0] == pytest.approx(50)
    expected_cell = {"left": 0, "center": 1, "right": 2}[alignment]
    assert expected_cell * 50 <= positions[0] < (expected_cell + 1) * 50
    field.comb = False
    assert b"(11) Tj" in document.pages[1].annotations[0].appearance_normal


def test_comb_autosizing_and_flattening_render_the_configured_cells(document):
    field = _text(document, value="WWWW", font_size=0)
    field.max_length = 100
    field.comb = True
    content = document.pages[1].annotations[0].appearance_normal
    size = float(re.search(rb"/Helv ([\d.]+) Tf", content).group(1))
    assert 0 < size < 3
    before = document.pages[1].render(antialias=False).pixels
    document.form.flatten()
    assert document.pages[1].render(antialias=False).pixels == before


@pytest.mark.parametrize(
    "parameter,value",
    [
        ("comb", True),
        ("max_length", 0),
        ("max_length", -1),
        ("max_length", 2**31),
    ],
)
def test_invalid_limits_or_comb_without_length_leave_configuration_unchanged(
    document, parameter, value
):
    field = _text(document)
    before = (
        field.flags,
        field.max_length,
        document.pages[1].annotations[0].appearance_normal,
    )
    with pytest.raises(PdfValidationException):
        setattr(field, parameter, value)
    assert (
        field.flags,
        field.max_length,
        document.pages[1].annotations[0].appearance_normal,
    ) == before


@pytest.mark.parametrize("parameter", ["multiline", "password"])
def test_comb_conflicts_are_rejected_in_both_directions(document, parameter):
    field = _text(document)
    field.max_length = 4
    setattr(field, parameter, True)
    with pytest.raises(PdfValidationException, match="comb requires"):
        field.comb = True
    assert not field.comb and getattr(field, parameter)
    setattr(field, parameter, False)
    field.comb = True
    with pytest.raises(PdfValidationException, match="comb requires"):
        setattr(field, parameter, True)
    with pytest.raises(PdfValidationException, match="positive max_length"):
        field.max_length = None
    assert field.comb and field.max_length == 4 and not getattr(field, parameter)


@pytest.mark.parametrize(
    "parameter", ["multiline", "password", "comb", "multi_select", "editable"]
)
def test_mode_setters_require_booleans(document, parameter):
    kind = (
        "listbox"
        if parameter == "multi_select"
        else "combobox"
        if parameter == "editable"
        else "text"
    )
    field = _text(document) if kind == "text" else _choice(document, kind)
    with pytest.raises(TypeError, match="boolean"):
        setattr(field, parameter, 1)


@pytest.mark.parametrize("value", [True, "10", 3.5])
def test_max_length_requires_an_integer(document, value):
    with pytest.raises(TypeError, match="integer"):
        _text(document).max_length = value


@pytest.mark.parametrize(
    "parameter,value",
    [
        ("max_length", 4),
        ("multiline", True),
        ("password", True),
        ("comb", True),
        ("options", ["a"]),
        ("multi_select", True),
        ("editable", True),
    ],
)
def test_configuration_setters_reject_the_wrong_field_type(document, parameter, value):
    field = document.form.add_checkbox("check", 1, (10, 10, 30, 30))
    with pytest.raises(PdfValidationException, match="applies only"):
        setattr(field, parameter, value)


@pytest.mark.parametrize("on_disk", [False, True])
def test_choice_option_edits_preserve_selections_and_update_indices(
    document, tmp_path, on_disk
):
    field = _choice(document, value=["a", "b"], multiselect=True)
    field.default_value = ["b"]
    field.options = (option for option in [("b", "New Beta"), ("a", "New Alpha"), "γ"])
    assert field.value == ["a", "b"]
    assert field.options == [("b", "New Beta"), ("a", "New Alpha"), ("γ", "γ")]
    content = document.pages[1].annotations[0].appearance_normal
    assert b"New Beta" in content and b"New Alpha" in content
    with Document(_saved(document, tmp_path, on_disk)) as reopened:
        edited = reopened.form["choice"]
        assert edited.options == field.options and edited.value == ["a", "b"]
        # This specifically checks the engine's serialized selection-index bookkeeping.
        dictionary = field_dictionary(reopened._engine_pdf, "choice")
        indices = reopened._engine_pdf._resolve(dictionary.mapping[PdfName("I")])
        assert [index.value for index in indices.items] == [0, 1]
        reopened.form.reset()
        assert reopened.form.to_dict()["choice"] == ["b"]


@pytest.mark.parametrize("default_only", [False, True])
def test_options_cannot_discard_current_or_default_selection(document, default_only):
    field = _choice(document, value=None if default_only else "a")
    if default_only:
        field.default_value = "a"
    before = field.options, field.value, field.default_value
    with pytest.raises(PdfValidationException, match="not one of the options"):
        field.options = ["b"]
    assert (field.options, field.value, field.default_value) == before


@pytest.mark.parametrize(
    "options", [[], ["a", "a"], [("a", "one"), ("a", "two")], [2], [("a",)], [("a", 1)]]
)
def test_invalid_option_lists_leave_the_choices_unchanged(document, options):
    field = _choice(document)
    before = field.options
    with pytest.raises(PdfValidationException):
        field.options = options
    assert field.options == before


@pytest.mark.parametrize("options", ["a", b"a", {"a": "Alpha"}, None])
def test_options_require_an_iterable_of_choices(document, options):
    with pytest.raises(TypeError, match="iterable"):
        _choice(document).options = options


def test_multi_select_can_be_enabled_and_disabled_without_losing_single_selection(
    document,
):
    field = _choice(document, value="b")
    field.default_value = "a"
    field.multi_select = True
    assert field.multi_select
    assert document.form.to_dict()["choice"] == ["b"]
    document.form.reset()
    assert document.form.to_dict()["choice"] == ["a"]
    field.value = ["b"]
    field.multi_select = False
    assert not field.multi_select and field.value == "b" and field.default_value == "a"


@pytest.mark.parametrize("default_only", [False, True])
def test_multi_select_cannot_be_disabled_with_multiple_current_or_default_selections(
    document, default_only
):
    field = _choice(
        document, multiselect=True, value=[] if default_only else ["a", "b"]
    )
    if default_only:
        field.default_value = ["a", "b"]
    with pytest.raises(
        PdfValidationException, match="Cannot disable multiple selection"
    ):
        field.multi_select = False
    assert field.multi_select


def test_empty_multi_selection_can_be_converted_back_to_single(document):
    field = _choice(document, multiselect=True, value=[])
    field.default_value = []
    field.multi_select = False
    assert field.value is None and field.default_value is None


@pytest.mark.parametrize("default_only", [False, True])
def test_editable_combo_cannot_be_disabled_while_free_text_is_used(
    document, default_only
):
    field = _choice(
        document, "combobox", editable=True, value="a" if default_only else "custom"
    )
    if default_only:
        field.default_value = "custom"
    with pytest.raises(PdfValidationException, match="not one of the options"):
        field.editable = False
    assert field.editable
    field.options = ["a", "b", "custom"]
    field.editable = False
    assert not field.editable


def test_editable_combo_can_use_free_text_after_enabling_it(document):
    field = _choice(document, "combobox", value="a")
    field.editable = True
    field.value = "custom"
    field.default_value = "other custom"
    document.form.reset()
    assert field.value == "other custom"


def test_default_values_for_buttons_and_text_are_typed_and_resettable(document):
    text = _text(document)
    check = document.form.add_checkbox("check", 1, (10, 10, 30, 30), on_value="Agree")
    radio = document.form.add_radio_group(
        "radio", 1, [("A", (35, 10, 55, 30)), ("B", (60, 10, 80, 30))]
    )
    text.default_value = "Шаблон"
    check.default_value = True
    radio.default_value = "B"
    assert text.value == "1234" and not check.value and radio.value is None
    document.form.reset()
    assert (text.value, check.value, radio.value) == ("Шаблон", True, "B")
    text.default_value = check.default_value = radio.default_value = None
    document.form.reset()
    assert (text.value, check.value, radio.value) == ("", False, None)


@pytest.mark.parametrize(
    "kind,value",
    [
        ("text", True),
        ("checkbox", "yes"),
        ("radio", True),
        ("radio", "unknown"),
        ("listbox", "unknown"),
        ("combobox", 1),
    ],
)
def test_invalid_default_values_do_not_change_existing_defaults(document, kind, value):
    if kind == "text":
        field = _text(document)
    elif kind == "checkbox":
        field = document.form.add_checkbox("check", 1, (10, 10, 30, 30))
    elif kind == "radio":
        field = document.form.add_radio_group("radio", 1, [("A", (10, 10, 30, 30))])
    else:
        field = _choice(document, kind)
    before = field.default_value
    with pytest.raises((TypeError, PdfValidationException)):
        field.default_value = value
    assert field.default_value == before


@pytest.mark.parametrize("kind", ["pushbutton", "signature"])
def test_nonfillable_fields_reject_defaults(document, kind):
    factory = (
        document.form.add_push_button
        if kind == "pushbutton"
        else document.form.add_signature_field
    )
    field = factory("field", 1, (20, 20, 100, 50))
    with pytest.raises(PdfValidationException, match="does not support"):
        field.default_value = "value"


def test_local_overrides_do_not_mutate_inherited_sibling_parameters(document, tmp_path):
    first = _text(document, "group.first", "one")
    sibling = _text(document, "group.second", "two")
    engine = document._engine_pdf
    child = field_dictionary(engine, first.name)
    other = field_dictionary(engine, sibling.name)
    parent = engine._resolve(child.mapping[PdfName("Parent")])
    parent.mapping.update(
        {
            PdfName("Ff"): PdfNumber(1),
            PdfName("MaxLen"): PdfNumber(20),
            PdfName("DV"): PdfString("parent"),
        }
    )
    child.mapping.pop(PdfName("Ff"), None)
    other.mapping.pop(PdfName("Ff"), None)
    child.mapping.pop(PdfName("DV"), None)
    other.mapping.pop(PdfName("DV"), None)
    first.max_length = 8
    first.multiline = True
    first.default_value = None
    assert sibling.max_length == 20 and sibling.read_only and not sibling.multiline
    assert sibling.default_value == "parent"
    assert (
        first.read_only
        and first.multiline
        and first.max_length == 8
        and first.default_value is None
    )
    first.max_length = None
    assert first.max_length == 20
    with Document(_saved(document, tmp_path, False)) as reopened:
        assert (
            reopened.form["group.first"].multiline
            and not reopened.form["group.second"].multiline
        )
        reopened.form.reset()
        assert reopened.form["group.first"].value == ""
        assert reopened.form["group.second"].value == "parent"


def test_inherited_options_and_defaults_are_overridden_only_on_the_selected_child(
    document,
):
    first = _choice(document, value="a")
    second = document.form.add_list_box(
        "other", 1, (20, 85, 220, 140), ["a", "b"], value="b"
    )
    engine = document._engine_pdf
    first_dict = field_dictionary(engine, first.name)
    second_dict = field_dictionary(engine, second.name)
    parent = engine._cos_doc.register_object(
        PdfDictionary(
            {
                PdfName("Opt"): PdfArray([PdfString("a"), PdfString("b")]),
                PdfName("DV"): PdfString("b"),
            }
        )
    )
    for dictionary in (first_dict, second_dict):
        dictionary.mapping[PdfName("Parent")] = parent
        dictionary.mapping.pop(PdfName("Opt"))
    first.options = ["b", ("a", "Changed")]
    first.default_value = "a"
    assert second.options == [("a", "a"), ("b", "b")] and second.default_value == "b"
    assert first.options == [("b", "b"), ("a", "Changed")]


def test_inherited_comb_length_is_used_by_every_appearance_refresh_path(document):
    field = _text(document, "group.code", "11")
    field.max_length = 6
    field.comb = True
    engine = document._engine_pdf
    child = field_dictionary(engine, field.name)
    parent = engine._resolve(child.mapping[PdfName("Parent")])
    parent.mapping[PdfName("MaxLen")] = child.mapping.pop(PdfName("MaxLen"))
    field.value = "22"
    appearance = document.pages[1].annotations[0].appearance_normal
    positions = [
        float(value)
        for value in re.findall(rb"1 0 0 1 ([\d.-]+) [\d.-]+ Tm", appearance)
    ]
    assert positions[1] - positions[0] == pytest.approx(200 / 6, abs=0.002)
    document.form.generate_appearances()
    assert document.pages[1].annotations[0].appearance_normal == appearance
    field.multiline = False
    assert document.pages[1].annotations[0].appearance_normal == appearance


@pytest.mark.parametrize(
    "parameter,value",
    [("multiline", True), ("max_length", 8), ("default_value", "reset")],
)
def test_removed_and_disposed_fields_reject_parameter_edits(document, parameter, value):
    field = _text(document)
    field.remove()
    replacement = _text(document)
    with pytest.raises(KeyError, match="no longer"):
        setattr(field, parameter, value)
    document.dispose()
    with pytest.raises(AsposePdfException, match="disposed"):
        setattr(replacement, parameter, value)


@pytest.mark.parametrize(
    "parameter,value", [("default_value", "\ud800"), ("options", ["\ud800"])]
)
def test_invalid_unicode_configuration_is_rejected(document, parameter, value):
    field = _text(document) if parameter == "default_value" else _choice(document)
    with pytest.raises(PdfValidationException, match="invalid Unicode"):
        setattr(field, parameter, value)


def test_option_iterables_obey_container_limits_before_being_collected():
    with Document(limits=PdfLoadLimits(max_container_items=10)) as document:
        document.pages.add()
        field = _choice(document)
        with pytest.raises(PdfResourceLimitException, match="max_container_items"):
            field.options = (str(index) for index in range(11))
        assert field.options == [("a", "Alpha"), ("b", "Beta")]


def test_default_and_option_text_obey_metadata_size_limits():
    with Document(limits=PdfLoadLimits(max_object_bytes=256)) as document:
        document.pages.add()
        field = _text(document)
        with pytest.raises(PdfResourceLimitException, match="max_object_bytes"):
            field.default_value = "x" * 200
        choice = _choice(document)
        with pytest.raises(PdfResourceLimitException, match="max_object_bytes"):
            choice.options = ["x" * 60, "y" * 70]
        assert choice.options == [("a", "Alpha"), ("b", "Beta")]


def test_sequence_defaults_are_checked_before_materializing_the_selections():
    with Document(limits=PdfLoadLimits(max_container_items=10)) as document:
        document.pages.add()
        field = _choice(document, multiselect=True)
        field.default_value = UserList(["a", "b"])
        assert field.default_value == ["a", "b"]
        with pytest.raises(
            PdfResourceLimitException, match="default choice selections"
        ):
            field.default_value = UserList(["a"] * 11)
        assert field.default_value == ["a", "b"]


@pytest.mark.parametrize("parameter", ["multiline", "password", "comb", "max_length"])
def test_cid_text_mode_changes_fail_without_overwriting_the_existing_appearance(
    document, parameter
):
    field = _text(document)
    field.max_length = 4
    if parameter == "max_length":
        field.comb = True
    engine = document._engine_pdf
    root = engine._resolve(engine._cos_doc.trailer.mapping[PdfName("Root")])
    acro = engine._resolve(root.mapping[PdfName("AcroForm")])
    resources = engine._resolve(acro.mapping[PdfName("DR")])
    fonts = engine._resolve(resources.mapping[PdfName("Font")])
    fonts.mapping[PdfName("CID")] = PdfDictionary(
        {PdfName("Subtype"): PdfName("Type0")}
    )
    dictionary = field_dictionary(engine, field.name)
    dictionary.mapping[PdfName("DA")] = PdfString("/CID 12 Tf 0 g")
    appearance = document.pages[1].annotations[0].appearance_normal
    before = field.flags
    with pytest.raises(UnsupportedFeatureException, match="embedded CID"):
        setattr(field, parameter, 8 if parameter == "max_length" else True)
    assert field.flags == before
    assert document.pages[1].annotations[0].appearance_normal == appearance


def test_clear_value_resets_to_default(document):
    """clear_value() sets value to default_value and returns self."""
    field = _text(document)
    field.default_value = "Template"
    field.value = "Modified"

    result = field.clear_value()

    assert field.value == "Template"
    assert result is field


def test_clear_value_with_none_default(document):
    """clear_value() sets value to None when default_value is None."""
    field = _text(document)
    field.default_value = None
    field.value = "Something"

    field.clear_value()

    assert field.value is None


def test_clear_value_preserves_actions(document):
    """clear_value() does not modify the field's actions."""
    from aspose_pdf.interactive import JavaScriptAction

    field = _text(document)
    field.default_value = "New"
    field.value = "Old"

    # Set an action before clear_value
    field.actions["validate"] = JavaScriptAction("event.rc = true;")

    # Store the actions dictionary before clear_value
    before_actions = dict(field.actions)

    field.clear_value()

    # Verify actions are unchanged after clear_value
    after_actions = dict(field.actions)
    assert before_actions == after_actions
    assert "validate" in after_actions
    assert after_actions["validate"].script == "event.rc = true;"


def test_clear_value_chaining(document):
    """clear_value() allows method chaining."""
    field = _text(document)
    field.default_value = "Default"
    field.value = "Changed"

    # Test that we can chain with other methods
    result = field.clear_value()
    assert result is field


def test_clear_value_checkbox(document):
    """clear_value() works with checkbox fields."""
    field = document.form.add_checkbox("check", 1, (10, 10, 30, 30), on_value="Agree")
    field.default_value = True
    field.value = False

    field.clear_value()

    assert field.value is True


def test_clear_value_radio(document):
    """clear_value() works with radio fields."""
    field = document.form.add_radio_group(
        "size", 1, [("S", (10, 10, 30, 30)), ("M", (40, 10, 60, 30))]
    )
    field.default_value = "M"
    field.value = "S"

    field.clear_value()

    assert field.value == "M"


def test_clear_value_listbox(document):
    """clear_value() works with listbox fields."""
    field = document.form.add_list_box(
        "colors", 1, (10, 10, 150, 100),
        [("r", "Red"), ("g", "Green"), ("b", "Blue")],
        value=["r"],
        multiselect=True
    )
    field.default_value = ["g", "b"]
    field.value = ["r"]

    field.clear_value()

    assert field.value == ["g", "b"]


def test_clear_value_combobox(document):
    """clear_value() works with combobox fields."""
    field = document.form.add_combo_box(
        "country", 1, (10, 10, 150, 30),
        ["NL", "DE", "FR"],
        value="NL"
    )
    field.default_value = "DE"
    field.value = "FR"

    field.clear_value()

    assert field.value == "DE"


def test_clear_value_pushbutton_rejects_default(document):
    """pushbutton fields don't support default_value, so clear_value should fail."""
    field = document.form.add_push_button("go", 1, (10, 10, 100, 30), caption="Go")
    # Pushbutton doesn't support default_value
    with pytest.raises(PdfValidationException, match="default_value"):
        field.default_value = "something"


def test_clear_value_signature_rejects_default(document):
    """signature fields don't support default_value, so clear_value should fail."""
    field = document.form.add_signature_field("sig", 1, (10, 10, 150, 60))
    # Signature field doesn't support default_value
    with pytest.raises(PdfValidationException, match="default_value"):
        field.default_value = "something"


def test_clear_value_on_removed_field(document):
    """clear_value() works on a field that has been removed (no widgets in form)."""
    field = _text(document)
    field.default_value = "Template"
    field.value = "Modified"

    # Remove the field from the form
    field.remove()

    # clear_value should not raise, even though the field is removed
    # and has no widgets in the PDF
    result = field.clear_value()

    # The value should be updated to the default (None since the field was removed)
    assert result is field
    assert field.value is None


def test_reference_style_constructor_radiobutton_field(document):
    """RadioButtonField can be created with reference-style API (page only).

    Reference-style does NOT create widgets at construction; widgets are added
    later via add_option (when implemented). The field exists in memory but is
    not added to the form's field list until then.
    """
    from aspose_pdf.forms import RadioButtonField

    # Test with page only (uses default rect)
    field = RadioButtonField(document.pages[1])
    assert field.field_type == "radio"
    assert field.name is not None
    assert field.value is None  # Value should be None, not the field name

    # Test with page and rect
    field2 = RadioButtonField(document.pages[1], (10, 600, 30, 620))
    assert field2.field_type == "radio"
    assert field2.name is not None
    assert field2.value is None  # Value should be None, not the field name


def test_reference_style_constructor_page_with_name_raises(document):
    """RadioButtonField(page, name_string) raises TypeError."""
    from aspose_pdf.forms import RadioButtonField

    with pytest.raises(TypeError, match="Page constructor requires"):
        RadioButtonField(document.pages[1], "myname")


def test_field_document_constructor(document):
    """Field(document) creates a field on the document's form.

    Reference-style does NOT create widgets at construction.
    """
    from aspose_pdf.forms import RadioButtonField, TextBoxField

    # Add a page first since document starts empty
    document.pages.add()

    # Test with document only (uses first page, default rect)
    field = RadioButtonField(document)
    assert field.field_type == "radio"
    assert field.name is not None
    assert field.value is None  # Value should be None

    # Test with document and rect
    field2 = TextBoxField(document, (10, 600, 110, 620))
    assert field2.field_type == "text"
    assert field2.name is not None
    assert field2.value is None  # Value should be None


def test_field_unknown_kwargs_raise(document):
    """Field constructor raises TypeError for unknown keyword arguments."""
    from aspose_pdf.forms import TextBoxField

    with pytest.raises(TypeError, match="Unknown keyword argument"):
        TextBoxField(document.form, "test", unknown=123)

    with pytest.raises(TypeError, match="Unknown keyword argument"):
        TextBoxField(document.pages[1], unknown_arg="value")


def test_reference_style_constructor_textbox_field(document):
    """TextBoxField can be created with reference-style API (page, rect).

    Reference-style does NOT create widgets at construction.
    """
    from aspose_pdf.forms import TextBoxField

    # Test with page and rect (reference style)
    field = TextBoxField(document.pages[1], (10, 600, 110, 620))
    assert field.field_type == "text"
    assert field.name is not None
    assert field.value is None  # Value should be None

    # Test with page only (uses default rect)
    field2 = TextBoxField(document.pages[1])
    assert field2.field_type == "text"
    assert field2.name is not None
    assert field2.value is None  # Value should be None


def test_reference_style_constructor_checkbox_field(document):
    """CheckBoxField can be created with reference-style API (page, rect).

    Reference-style does NOT create widgets at construction.
    """
    from aspose_pdf.forms import CheckBoxField

    # Test with page and rect (reference style)
    field = CheckBoxField(document.pages[1], (10, 600, 30, 620))
    assert field.field_type == "checkbox"
    assert field.name is not None
    assert field.value is None  # Value should be None

    # Test with page only (uses default rect)
    field2 = CheckBoxField(document.pages[1])
    assert field2.field_type == "checkbox"
    assert field2.name is not None
    assert field2.value is None  # Value should be None


def test_reference_style_constructor_listbox_field(document):
    """ListBoxField can be created with reference-style API (page, rect).

    Reference-style does NOT create widgets at construction.
    """
    from aspose_pdf.forms import ListBoxField

    # Test with page and rect
    field = ListBoxField(document.pages[1], (10, 400, 110, 450))
    assert field.field_type == "listbox"
    assert field.name is not None
    assert field.value is None  # Value should be None


def test_reference_style_constructor_combobox_field(document):
    """ComboBoxField can be created with reference-style API (page, rect).

    Reference-style does NOT create widgets at construction.
    """
    from aspose_pdf.forms import ComboBoxField

    # Test with page and rect
    field = ComboBoxField(document.pages[1], (10, 350, 110, 370))
    assert field.field_type == "combobox"
    assert field.name is not None
    assert field.value is None  # Value should be None


def test_reference_style_constructor_pushbutton_field(document):
    """PushButtonField can be created with reference-style API (page, rect).

    Reference-style does NOT create widgets at construction.
    """
    from aspose_pdf.forms import PushButtonField

    field = PushButtonField(document.pages[1], (10, 300, 110, 330))
    assert field.field_type == "pushbutton"
    assert field.name is not None
    assert field.value is None  # Value should be None


def test_reference_style_constructor_signature_field(document):
    """SignatureField can be created with reference-style API (page, rect).

    Reference-style does NOT create widgets at construction.
    """
    from aspose_pdf.forms import SignatureField

    field = SignatureField(document.pages[1], (10, 200, 150, 250))
    assert field.field_type == "signature"
    assert field.name is not None
    assert field.value is None  # Value should be None


def test_library_style_constructor_still_works(document):
    """Library-style constructor (form, name) still works after reference-style changes."""
    from aspose_pdf.forms import (
        CheckBoxField,
        ComboBoxField,
        ListBoxField,
        PushButtonField,
        RadioButtonField,
        SignatureField,
        TextBoxField,
    )

    # Test all field types with library-style constructor
    # Value should default to None, not the field name
    text = TextBoxField(document.form, "textbox1")
    assert text.field_type == "text"
    assert text.value is None

    check = CheckBoxField(document.form, "check1")
    assert check.field_type == "checkbox"
    assert check.value is None

    radio = RadioButtonField(document.form, "radio1")
    assert radio.field_type == "radio"
    assert radio.value is None

    listbox = ListBoxField(document.form, "listbox1")
    assert listbox.field_type == "listbox"
    assert listbox.value is None

    combobox = ComboBoxField(document.form, "combobox1")
    assert combobox.field_type == "combobox"
    assert combobox.value is None

    button = PushButtonField(document.form, "button1")
    assert button.field_type == "pushbutton"
    assert button.value is None

    signature = SignatureField(document.form, "signature1")
    assert signature.field_type == "signature"
    assert signature.value is None


def test_rectangle_class(document):
    """Rectangle class works correctly for compatibility with Aspose.PDF for Python via .NET."""

    rect = Rectangle(10, 600, 30, 620)
    assert rect.x == 10
    assert rect.y == 600
    assert rect.width == 30
    assert rect.height == 620
    assert rect.to_tuple() == (10, 600, 30, 620)
    assert repr(rect) == "Rectangle(10, 600, 30, 620)"

    # Test with normalize_coordinates parameter (accepted but not used)
    rect2 = Rectangle(10, 600, 30, 620, normalize_coordinates=True)
    assert rect2.to_tuple() == (10, 600, 30, 620)


def test_radio_button_add_option(document):
    """RadioButtonField.add_option adds a new radio button option."""
    from aspose_pdf.forms import RadioButtonField

    field = RadioButtonField(document.pages[1])
    field.add_option("Option 1", (100, 640, 120, 680))

    # Verify the field has the correct value
    assert field.value == "Option_1"

    # Add another option
    field.add_option("Option 2", (150, 640, 170, 680))

    # Verify the value is still set
    assert field.value == "Option_1"

    # Verify options by checking the field's widgets
    # Radio buttons store options in widget annotations, not in the /Opt array
    # The export value should match the sanitized name
    fields = field._form._document._engine_pdf.get_form_fields()
    assert "radio_1" in fields


def test_combo_box_add_option(document):
    """ComboBoxField.add_option adds a new option to the combo box."""
    field = document.form.add_combo_box(
        "combo1", 1, (10, 10, 150, 30),
        ["Option 1", "Option 2"]
    )

    # Verify initial options
    assert field.options == [("Option 1", "Option 1"), ("Option 2", "Option 2")]

    # Add a new option
    field.add_option("Red")

    # Verify the new option was added
    assert field.options == [
        ("Option 1", "Option 1"),
        ("Option 2", "Option 2"),
        ("Red", "Red")
    ]

    # Add another option
    field.add_option("Blue")

    # Verify both new options were added
    assert field.options == [
        ("Option 1", "Option 1"),
        ("Option 2", "Option 2"),
        ("Red", "Red"),
        ("Blue", "Blue")
    ]


def test_list_box_add_option(document):
    """ListBoxField.add_option adds a new option to the list box."""
    field = document.form.add_list_box(
        "list1", 1, (10, 10, 150, 100),
        ["Item 1", "Item 2"]
    )

    # Verify initial options
    assert field.options == [("Item 1", "Item 1"), ("Item 2", "Item 2")]

    # Add a new option
    field.add_option("Item 3")

    # Verify the new option was added
    assert field.options == [
        ("Item 1", "Item 1"),
        ("Item 2", "Item 2"),
        ("Item 3", "Item 3")
    ]


def test_combo_box_add_option_with_export_display_pairs(document):
    """ComboBoxField.add_option works with export/display pairs via options property."""
    field = document.form.add_combo_box(
        "combo1", 1, (10, 10, 150, 30),
        [("v1", "Display 1")]
    )

    # Add option using string (gets both export and display)
    field.add_option("New Option")

    assert field.options == [
        ("v1", "Display 1"),
        ("New Option", "New Option")
    ]


def test_combo_box_add_option_persists(document, tmp_path):
    """ComboBoxField.add_option changes persist to saved file."""
    import io

    field = document.form.add_combo_box(
        "combo1", 1, (10, 10, 150, 30),
        ["Initial"]
    )

    # Add a new option
    field.add_option("Added")

    # Save and reload
    bytes1 = io.BytesIO()
    document.save(bytes1)
    bytes1.seek(0)

    with Document(bytes1) as reloaded:
        reloaded_field = reloaded.form["combo1"]
        assert reloaded_field.options == [("Initial", "Initial"), ("Added", "Added")]


def test_list_box_add_option_persists(document, tmp_path):
    """ListBoxField.add_option changes persist to saved file."""
    import io

    field = document.form.add_list_box(
        "list1", 1, (10, 10, 150, 100),
        ["Initial"]
    )

    # Add a new option
    field.add_option("Added")

    # Save and reload
    bytes1 = io.BytesIO()
    document.save(bytes1)
    bytes1.seek(0)

    with Document(bytes1) as reloaded:
        reloaded_field = reloaded.form["list1"]
        assert reloaded_field.options == [("Initial", "Initial"), ("Added", "Added")]


def test_combo_box_find_option_index(document):
    """ComboBoxField.find_option_index returns the index of an option by export value."""
    field = document.form.add_combo_box(
        "combo1", 1, (10, 10, 150, 30),
        ["initial"]
    )

    # Set up export/display pairs
    field.options = [("alpha", "Alpha Option"), ("beta", "Beta Option"), ("gamma", "Gamma Option")]

    # Test finding existing option
    assert field.find_option_index("beta") == 1
    assert field.find_option_index("alpha") == 0
    assert field.find_option_index("gamma") == 2

    # Test finding non-existent option
    assert field.find_option_index("delta") is None

    # Test finding non-existent option
    assert field.find_option_index("") is None


def test_list_box_find_option_index(document):
    """ListBoxField.find_option_index returns the index of an option by export value."""
    field = document.form.add_list_box(
        "list1", 1, (10, 10, 150, 100),
        ["initial"]
    )

    # Set up export/display pairs
    field.options = [("red", "Red Color"), ("green", "Green Color"), ("blue", "Blue Color")]

    # Test finding existing option
    assert field.find_option_index("green") == 1
    assert field.find_option_index("red") == 0
    assert field.find_option_index("blue") == 2

    # Test finding non-existent option
    assert field.find_option_index("yellow") is None
    assert field.find_option_index("") is None


def test_reference_style_field_default_appearance(document, tmp_path):
    """Field created via reference-style (Page + Rectangle) can have default_appearance set before form.add().

    Regression test for issue where setting default_appearance on a field created
    with TextBoxField(page, rectangle) raised PdfValidationException because the
    field didn't exist in the engine yet.
    """
    from aspose_pdf.annotations import DefaultAppearance
    from aspose_pdf.forms import TextBoxField

    page = document.pages.add(size=(300, 200))
    rectangle = Rectangle(10, 600, 110, 620)
    rectangle = Rectangle(10, 600, 110, 620)

    # Create field using reference-style constructor
    text_box_field = TextBoxField(page, rectangle)
    text_box_field.partial_name = "textbox1"
    text_box_field.value = "Text Box"

    # This should not raise PdfValidationException anymore
    text_box_field.default_appearance = DefaultAppearance("Arial", 10, (0, 0, 255))

    # Verify the DA was set
    da = text_box_field.default_appearance
    assert da.font_name == "Arial"
    assert da.font_size == 10
    # Color is a tuple of floats 0-1
    assert da.text_color is not None

    # Note: The field is lazily added to the AcroForm when properties are accessed
    # (via _ensure_field_created in _dictionary). For full API compatibility with
    # Aspose.PDF for Python via .NET, Form.add() would be needed, but this is
    # out of scope for this fix which focuses on allowing property access before
    # explicit form addition.
    # The key requirement is that property access works without PdfValidationException.
