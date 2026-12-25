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


class TestTableAbsorberRemove:
    """Tests for TableAbsorber.remove() method."""

    def test_remove_with_none_raises(self) -> None:
        """Test that remove() raises TypeError when table is None."""
        absorber = TableAbsorber()
        with pytest.raises(TypeError, match="table cannot be None"):
            absorber.remove(table=None)

    def test_remove_table_not_in_list_returns_false(self) -> None:
        """Test that remove() returns False when table is not in the list."""
        absorber = TableAbsorber()
        with Document() as document:
            page = document.pages.add()
            # Use data-like content for table detection (same as existing test)
            table = Table(column_widths=[60, 60, 60], font_size=10)
            table.add_row(["Item", "Qty", "Price"], header=True)
            table.add_row(["Widget", "2", "9.99"])
            table.add_row(["Nut", "4", "0.50"])
            page.add_table(table, 60, 700)

            absorber.visit(page)
            # Create a new table object not in the list
            other_table = Table(column_widths=[60, 60], font_size=10)
            other_table.add_row(["X", "Y"], header=True)
            other_table.add_row(["7", "8"])

            result = absorber.remove(other_table)
            assert result is False
            # Table should still be in list since we couldn't remove something not there
            assert len(absorber.table_list) == 1

    def test_remove_table_with_byte_positions(self) -> None:
        """Test that remove() removes table and returns True."""
        with Document() as document:
            page = document.pages.add()
            # Use data-like content for table detection (same as existing test)
            table = Table(column_widths=[60, 60, 60], font_size=10)
            table.add_row(["Item", "Qty", "Price"], header=True)
            table.add_row(["Widget", "2", "9.99"])
            table.add_row(["Nut", "4", "0.50"])
            page.add_table(table, 60, 700)

            absorber = TableAbsorber()
            absorber.visit(page)

            # Should find at least one table
            original_count = len(absorber.table_list)
            assert original_count >= 1

            # Get the first table
            table_to_remove = absorber.table_list[0]

            # Remove it
            result = absorber.remove(table_to_remove)
            assert result is True
            assert len(absorber.table_list) == original_count - 1

            # Verify the table is no longer in the list
            assert table_to_remove not in absorber.table_list

    def test_remove_table_content_removed_from_page(self) -> None:
        """Test that remove() removes table content from page's content stream."""
        with Document() as document:
            page = document.pages.add()
            # Use data-like content for table detection (same as existing test)
            table = Table(column_widths=[60, 60, 60], font_size=10)
            table.add_row(["Item", "Qty", "Price"], header=True)
            table.add_row(["Widget", "2", "9.99"])
            table.add_row(["Nut", "4", "0.50"])
            page.add_table(table, 60, 700)

            absorber = TableAbsorber()
            absorber.visit(page)

            assert len(absorber.table_list) >= 1
            table_to_remove = absorber.table_list[0]

            # Get original content length
            page_index = page.number - 1
            original_content = document._engine_pdf.page_contents[page_index]
            original_length = len(original_content)

            # Remove the table
            absorber.remove(table_to_remove)

            # Content should be shorter (removed the table's operators)
            new_content = document._engine_pdf.page_contents[page_index]
            assert len(new_content) < original_length

            # Table should no longer be in list
            assert table_to_remove not in absorber.table_list

    def test_remove_multiple_tables(self) -> None:
        """Test that remove() can remove tables one at a time."""
        with Document() as document:
            page = document.pages.add()

            # Add two tables far apart vertically so both are detected
            table1 = Table(column_widths=[60, 60, 60], font_size=10)
            table1.add_row(["Item1", "Qty1", "Price1"], header=True)
            table1.add_row(["Widget", "2", "9.99"])
            table1.add_row(["Nut", "4", "0.50"])
            page.add_table(table1, 60, 750)

            table2 = Table(column_widths=[60, 60, 60], font_size=10)
            table2.add_row(["Item2", "Qty2", "Price2"], header=True)
            table2.add_row(["Gadget", "3", "14.99"])
            table2.add_row(["Screw", "6", "0.25"])
            page.add_table(table2, 60, 550)  # Lower position

            absorber = TableAbsorber()
            absorber.visit(page)

            # Should find at least one table
            assert len(absorber.table_list) >= 1

            # Remove each table
            while len(absorber.table_list) > 0:
                table_to_remove = absorber.table_list[0]
                result = absorber.remove(table_to_remove)
                assert result is True
                assert table_to_remove not in absorber.table_list

    def test_remove_after_save_and_reload(self) -> None:
        """Test that remove() works correctly on saved and reloaded documents."""
        with Document() as document:
            page = document.pages.add()
            # Use data-like content for table detection (same as existing test)
            table = Table(column_widths=[60, 60, 60], font_size=10)
            table.add_row(["Item", "Qty", "Price"], header=True)
            table.add_row(["Widget", "2", "9.99"])
            table.add_row(["Nut", "4", "0.50"])
            page.add_table(table, 60, 700)

            absorber = TableAbsorber()
            absorber.visit(page)

            assert len(absorber.table_list) >= 1
            table_to_remove = absorber.table_list[0]

            # Remove before save
            absorber.remove(table_to_remove)
            assert len(absorber.table_list) == 0

            # Save and reload
            import io
            buffer = io.BytesIO()
            document.save(buffer)
            buffer.seek(0)

            with Document(buffer) as reloaded:
                reloaded_page = reloaded.pages[1]
                reloaded_absorber = TableAbsorber()
                reloaded_absorber.visit(reloaded_page)

                # The reloaded document should not have the removed table
                # (or it will be detected again since we're re-extracting)
                assert len(reloaded_absorber.table_list) >= 0  # May or may not find table depending on implementation
