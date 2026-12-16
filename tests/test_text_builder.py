"""Tests for TextBuilder class."""
from __future__ import annotations

from typing import Any

import pytest

from aspose_pdf.text import Position, TextBuilder, TextFragment


class TestTextBuilder:
    """Tests for the TextBuilder class."""

    def test_text_builder_constructor_with_page(self, mock_page) -> None:
        """TextBuilder(page) creates a builder instance."""
        builder = TextBuilder(mock_page)
        assert builder.page is mock_page
        assert builder.operator_collection is None

    def test_text_builder_constructor_with_operator_collection_none(self, mock_page) -> None:
        """TextBuilder(page, None) creates a builder instance."""
        builder = TextBuilder(mock_page, None)
        assert builder.page is mock_page
        assert builder.operator_collection is None

    def test_text_builder_constructor_with_non_none_operator_collection_raises(self, mock_page) -> None:
        """TextBuilder(page, non_none) raises TypeError."""
        with pytest.raises(TypeError, match="operator_collection is not supported"):
            TextBuilder(mock_page, object())

    def test_text_builder_constructor_with_none_page_raises(self) -> None:
        """TextBuilder(None) raises TypeError."""
        with pytest.raises(TypeError, match="page cannot be None"):
            TextBuilder(None)

    def test_append_text_single_fragment(self, mock_page) -> None:
        """append_text(single_fragment) renders the fragment."""
        fragment = TextFragment(text="Hello, world!", rect=(100.0, 600.0, 200.0, 620.0))
        fragment.text_state.font_size = 12.0
        fragment.text_state.font_name = "Helvetica"

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        assert len(mock_page.add_text_calls) == 1
        call = mock_page.add_text_calls[0]
        assert call["text"] == "Hello, world!"
        assert call["x"] == 100.0
        assert call["y"] == 600.0
        assert call["font_size"] == 12.0

    def test_append_text_list_of_fragments(self, mock_page) -> None:
        """append_text(list_of_fragments) renders all fragments."""
        fragment1 = TextFragment(text="First", rect=(10.0, 20.0, 50.0, 30.0))
        fragment1.text_state.font_size = 10.0

        fragment2 = TextFragment(text="Second", rect=(30.0, 40.0, 80.0, 50.0))
        fragment2.text_state.font_size = 11.0

        builder = TextBuilder(mock_page)
        builder.append_text([fragment1, fragment2])

        assert len(mock_page.add_text_calls) == 2
        assert mock_page.add_text_calls[0]["text"] == "First"
        assert mock_page.add_text_calls[1]["text"] == "Second"

    def test_append_text_tuple_of_fragments(self, mock_page) -> None:
        """append_text(tuple_of_fragments) renders all fragments."""
        fragment1 = TextFragment(text="First", rect=(10.0, 20.0, 50.0, 30.0))
        fragment1.text_state.font_size = 10.0

        fragment2 = TextFragment(text="Second", rect=(30.0, 40.0, 80.0, 50.0))
        fragment2.text_state.font_size = 11.0

        builder = TextBuilder(mock_page)
        builder.append_text((fragment1, fragment2))

        assert len(mock_page.add_text_calls) == 2

    def test_append_text_with_none_fragment_raises(self, mock_page) -> None:
        """append_text(None) raises TypeError."""
        builder = TextBuilder(mock_page)
        with pytest.raises(TypeError, match="text_fragment cannot be None"):
            builder.append_text(None)

    def test_append_text_with_invalid_type_raises(self, mock_page) -> None:
        """append_text(invalid_type) raises TypeError."""
        builder = TextBuilder(mock_page)
        with pytest.raises(TypeError, match="Expected TextFragment"):
            builder.append_text("not a fragment")

    def test_append_text_empty_string_fragment(self, mock_page) -> None:
        """append_text(fragment with empty text) does nothing."""
        fragment = TextFragment(text="", rect=(0.0, 0.0, 10.0, 20.0))

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        assert len(mock_page.add_text_calls) == 0

    def test_append_text_position_setter(self, mock_page) -> None:
        """append_text respects fragment.position when rect is set."""
        fragment = TextFragment(text="Test", rect=(0.0, 0.0, 50.0, 20.0))
        fragment.position = Position(50.0, 100.0)
        fragment.text_state.font_size = 14.0

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        call = mock_page.add_text_calls[0]
        assert call["x"] == 50.0
        assert call["y"] == 100.0

    def test_append_text_with_position(self, mock_page) -> None:
        """append_text respects fragment position."""
        fragment = TextFragment(text="Test", rect=(50.0, 100.0, 100.0, 120.0))
        fragment.text_state.font_size = 14.0

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        call = mock_page.add_text_calls[0]
        assert call["x"] == 50.0
        assert call["y"] == 100.0


class MockPage:
    """Mock page for testing TextBuilder."""

    def __init__(self) -> None:
        self.add_text_calls: list[dict] = []

    def add_text(
        self,
        text: str,
        x: float,
        y: float,
        font_size: float = 12.0,
        font_name: str | None = None,
        font: Any = None,
        color: Any = (0.0, 0.0, 0.0),
        tag: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
        layout: Any = None,
    ) -> None:
        self.add_text_calls.append({
            "text": text,
            "x": x,
            "y": y,
            "font_size": font_size,
            "font_name": font_name,
            "font": font,
            "color": color,
            "tag": tag,
            "actual_text": actual_text,
            "artifact": artifact,
            "layout": layout,
        })


@pytest.fixture
def mock_page() -> MockPage:
    """Provide a mock page for testing."""
    return MockPage()
