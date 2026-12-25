"""Tests for TableAbsorber class."""
from __future__ import annotations

import pytest

from aspose_pdf import Document, ExtractedTable, Table
from aspose_pdf.text import TableAbsorber, TextSearchOptions


class TestTableAbsorber:
    """Tests for TableAbsorber class."""

    def test_table_absorber_construction_no_args(self) -> None:
        """Test that TableAbsorber can be constructed with no arguments."""
        absorber = TableAbsorber()
        assert absorber is not None

    def test_table_absorber_construction_with_none(self) -> None:
        """Test that TableAbsorber can be constructed with text_search_options=None."""
        absorber = TableAbsorber(text_search_options=None)
        assert absorber is not None

    def test_table_absorber_construction_with_text_search_options_raises(
        self,
    ) -> None:
        """Test that TableAbsorber raises TypeError when text_search_options is not None."""
        opts = TextSearchOptions()
        with pytest.raises(TypeError, match="text_search_options"):
            TableAbsorber(text_search_options=opts)

    def test_table_absorber_visit_with_none_raises(self) -> None:
        """Test that TableAbsorber.visit raises TypeError when page is None."""
        absorber = TableAbsorber()
        with pytest.raises(TypeError, match="page cannot be None"):
            absorber.visit(page=None)

    def test_table_absorber_visit_with_invalid_page_raises(self) -> None:
        """Test that TableAbsorber.visit raises TypeError when page is not a Page."""
        absorber = TableAbsorber()
        with pytest.raises(TypeError, match="page must be a Page"):
            absorber.visit(page="not a page")

    def test_table_absorber_table_list_empty_before_visit(self) -> None:
        """Test that table_list is empty before visit."""
        absorber = TableAbsorber()
        assert absorber.table_list == []

    def test_table_absorber_table_list_after_visit(self) -> None:
        """Test that table_list is populated after visit."""
        with Document() as document:
            page = document.pages.add()
            page.add_text("A B C", 60, 700)
            absorber = TableAbsorber()
            absorber.visit(page)
            # The page has no table, so table_list should be empty
            assert absorber.table_list == []

    def test_table_absorber_table_list_with_actual_table(self) -> None:
        """Test that table_list contains tables when they are present."""
        with Document() as document:
            page = document.pages.add()
            # Use Table.add_table which is detected by the layout analyzer
            # Need header row and 3 rows for detection
            table = Table(column_widths=[60, 60, 60], font_size=10)
            table.add_row(["Item", "Qty", "Price"], header=True)
            table.add_row(["Widget", "2", "9.99"])
            table.add_row(["Nut", "4", "0.50"])
            page.add_table(table, 60, 700)

            absorber = TableAbsorber()
            absorber.visit(page)

            # Should find at least one table (layout analyzer detects the grid)
            assert len(absorber.table_list) >= 1
            assert isinstance(absorber.table_list[0], ExtractedTable)
            assert absorber.table_list[0].row_count == 3
            assert absorber.table_list[0].column_count == 3

    def test_table_absorber_can_be_used_multiple_times(self) -> None:
        """Test that TableAbsorber can be used to visit multiple pages."""
        with Document() as document:
            page1 = document.pages.add()
            page1.add_text("No table on page 1", 60, 700)

            page2 = document.pages.add()
            # Need more realistic content for table detection
            table = Table(column_widths=[60, 60, 60], font_size=10)
            table.add_row(["Product", "Quantity", "Price"], header=True)
            table.add_row(["Gadget", "5", "12.99"])
            table.add_row(["Gizmo", "10", "7.50"])
            page2.add_table(table, 60, 700)

            absorber = TableAbsorber()
            absorber.visit(page1)
            assert absorber.table_list == []

            absorber.visit(page2)
            assert len(absorber.table_list) >= 1
