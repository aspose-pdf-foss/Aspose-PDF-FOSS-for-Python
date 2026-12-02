"""Tests for PdfFileEditor.concatenate() overloads."""

from __future__ import annotations

import io

import pytest

from aspose_pdf import Document, PdfFileEditor


def _pdf_with_text(text: str) -> bytes:
    buf = io.BytesIO()
    with Document() as doc:
        page = doc.pages.add()
        page.add_text(text, 72, 700, font_size=12)
        doc.save(buf)
    return buf.getvalue()


class TestPdfFileEditorConcatenate:
    """Test PdfFileEditor.concatenate() overloads."""

    def test_concatenate_two_files(self, tmp_path):
        """concatenate(first_input_file, sec_input_file, output_file) works."""
        first = tmp_path / "first.pdf"
        second = tmp_path / "second.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First page", 72, 700)
            doc.save(first)

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Second page", 72, 700)
            doc.save(second)

        editor = PdfFileEditor()
        result = editor.concatenate(str(first), str(second), str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 2
            assert "First page" in doc.pages[1].extract_text()
            assert "Second page" in doc.pages[2].extract_text()

    def test_concatenate_three_files_with_blank(self, tmp_path):
        """concatenate(first, second, blank_page_file, output) works."""
        first = tmp_path / "first.pdf"
        second = tmp_path / "second.pdf"
        blank = tmp_path / "blank.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First page", 72, 700)
            doc.save(first)

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Second page", 72, 700)
            doc.save(second)

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Blank page content", 72, 700)
            doc.save(blank)

        editor = PdfFileEditor()
        result = editor.concatenate(str(first), str(second), str(blank), str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 3
            assert "First page" in doc.pages[1].extract_text()
            assert "Second page" in doc.pages[2].extract_text()
            assert "Blank page content" in doc.pages[3].extract_text()

    def test_concatenate_three_files_with_blank_multi_page_file(self, tmp_path):
        """When blank file has multiple pages, only first page is used (regression test for issue 4a8699a2575bfaa1)."""
        first = tmp_path / "first.pdf"
        second = tmp_path / "second.pdf"
        blank = tmp_path / "blank.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First page", 72, 700)
            doc.save(first)

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Second page", 72, 700)
            doc.save(second)

        # Blank file with 3 pages - only the first page should be used as separator
        with Document() as doc:
            for i in range(3):
                page = doc.pages.add()
                page.add_text(f"Blank page {i+1} content", 72, 700)
            doc.save(str(blank))

        editor = PdfFileEditor()
        result = editor.concatenate(str(first), str(second), str(blank), str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            # Expected: 1 page from first + 1 blank page + 1 page from second = 3 total
            # (not 4 = 1+3 from blank file)
            assert doc.page_count == 3, f"Expected 3 pages, got {doc.page_count}"
            assert "First page" in doc.pages[1].extract_text()
            assert "Second page" in doc.pages[2].extract_text()
            # The first page of the blank file should appear as page 3
            assert "Blank page 1 content" in doc.pages[3].extract_text()
            assert "Blank page 2 content" not in doc.pages[3].extract_text()
            assert "Blank page 3 content" not in doc.pages[3].extract_text()

    def test_concatenate_three_files_with_blank_empty_file(self, tmp_path):
        """Empty blank file is handled as a no-op (concatenates first and second only)."""
        first = tmp_path / "first.pdf"
        second = tmp_path / "second.pdf"
        blank = tmp_path / "blank.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First page", 72, 700)
            doc.save(first)

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Second page", 72, 700)
            doc.save(second)

        # Empty blank file (0 pages)
        with Document() as doc:
            doc.save(str(blank))

        editor = PdfFileEditor()
        result = editor.concatenate(str(first), str(second), str(blank), str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            # Expected: 1 page from first + 1 page from second = 2 total
            assert doc.page_count == 2, f"Expected 2 pages, got {doc.page_count}"
            assert "First page" in doc.pages[1].extract_text()
            assert "Second page" in doc.pages[2].extract_text()

    def test_concatenate_list_of_files(self, tmp_path):
        """concatenate(inputs: list[str], output) still works (backward compat)."""
        files = []
        for i in range(3):
            f = tmp_path / f"file{i}.pdf"
            with Document() as doc:
                page = doc.pages.add()
                page.add_text(f"Page {i}", 72, 700)
                doc.save(f)
            files.append(str(f))

        output = tmp_path / "output.pdf"
        editor = PdfFileEditor()
        result = editor.concatenate(files, str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 3
            assert "Page 0" in doc.pages[1].extract_text()
            assert "Page 1" in doc.pages[2].extract_text()
            assert "Page 2" in doc.pages[3].extract_text()

    def test_concatenate_two_streams(self, tmp_path):
        """concatenate(first_stream, second_stream, output_stream) works."""
        first_bytes = _pdf_with_text("First stream")
        second_bytes = _pdf_with_text("Second stream")

        first_stream = io.BytesIO(first_bytes)
        second_stream = io.BytesIO(second_bytes)
        output_stream = io.BytesIO()

        editor = PdfFileEditor()
        result = editor.concatenate(first_stream, second_stream, output_stream)

        assert result is True

        output_stream.seek(0)
        result_doc = Document(output_stream.read())
        assert result_doc.page_count == 2
        assert "First stream" in result_doc.pages[1].extract_text()
        assert "Second stream" in result_doc.pages[2].extract_text()

    def test_concatenate_three_streams_with_blank(self, tmp_path):
        """concatenate(first, second, blank_stream, output_stream) works."""
        first_bytes = _pdf_with_text("First stream")
        second_bytes = _pdf_with_text("Second stream")
        blank_bytes = _pdf_with_text("Blank stream")

        first_stream = io.BytesIO(first_bytes)
        second_stream = io.BytesIO(second_bytes)
        blank_stream = io.BytesIO(blank_bytes)
        output_stream = io.BytesIO()

        editor = PdfFileEditor()
        result = editor.concatenate(first_stream, second_stream, blank_stream, output_stream)

        assert result is True

        output_stream.seek(0)
        result_doc = Document(output_stream.read())
        assert result_doc.page_count == 3
        assert "First stream" in result_doc.pages[1].extract_text()
        assert "Second stream" in result_doc.pages[2].extract_text()
        assert "Blank stream" in result_doc.pages[3].extract_text()

    def test_concatenate_three_streams_with_blank_multi_page_file(self, tmp_path):
        """When blank stream has multiple pages, only first page is used (regression test for issue 4a8699a2575bfaa1)."""
        first_bytes = _pdf_with_text("First stream")
        second_bytes = _pdf_with_text("Second stream")
        # Blank stream with 3 pages
        blank_buf = io.BytesIO()
        with Document() as doc:
            for i in range(3):
                page = doc.pages.add()
                page.add_text(f"Blank stream page {i+1}", 72, 700)
            doc.save(blank_buf)
        blank_bytes = blank_buf.getvalue()

        first_stream = io.BytesIO(first_bytes)
        second_stream = io.BytesIO(second_bytes)
        blank_stream = io.BytesIO(blank_bytes)
        output_stream = io.BytesIO()

        editor = PdfFileEditor()
        result = editor.concatenate(first_stream, second_stream, blank_stream, output_stream)

        assert result is True

        output_stream.seek(0)
        result_doc = Document(output_stream.read())
        # Expected: 1 + 1 + 1 = 3 pages (not 4 = 1+3 from blank file)
        assert result_doc.page_count == 3, f"Expected 3 pages, got {result_doc.page_count}"
        assert "First stream" in result_doc.pages[1].extract_text()
        assert "Second stream" in result_doc.pages[2].extract_text()
        # The first page of the blank stream should appear as page 3
        assert "Blank stream page 1" in result_doc.pages[3].extract_text()
        assert "Blank stream page 2" not in result_doc.pages[3].extract_text()
        assert "Blank stream page 3" not in result_doc.pages[3].extract_text()

    def test_concatenate_three_streams_with_blank_empty_stream(self, tmp_path):
        """Empty blank stream is handled as a no-op (concatenates first and second only)."""
        first_bytes = _pdf_with_text("First stream")
        second_bytes = _pdf_with_text("Second stream")
        # Empty blank stream (0 pages)
        blank_buf = io.BytesIO()
        with Document() as doc:
            doc.save(blank_buf)
        blank_bytes = blank_buf.getvalue()

        first_stream = io.BytesIO(first_bytes)
        second_stream = io.BytesIO(second_bytes)
        blank_stream = io.BytesIO(blank_bytes)
        output_stream = io.BytesIO()

        editor = PdfFileEditor()
        result = editor.concatenate(first_stream, second_stream, blank_stream, output_stream)

        assert result is True

        output_stream.seek(0)
        result_doc = Document(output_stream.read())
        # Expected: 1 + 1 = 2 pages (empty blank file is a no-op)
        assert result_doc.page_count == 2, f"Expected 2 pages, got {result_doc.page_count}"
        assert "First stream" in result_doc.pages[1].extract_text()
        assert "Second stream" in result_doc.pages[2].extract_text()

    def test_concatenate_list_of_streams(self, tmp_path):
        """concatenate(input_streams: list[BinaryIO], output) works."""
        streams = []
        for i in range(3):
            pdf_bytes = _pdf_with_text(f"Stream {i}")
            streams.append(io.BytesIO(pdf_bytes))

        output_stream = io.BytesIO()

        editor = PdfFileEditor()
        result = editor.concatenate(streams, output_stream)

        assert result is True

        output_stream.seek(0)
        result_doc = Document(output_stream.read())
        assert result_doc.page_count == 3
        assert "Stream 0" in result_doc.pages[1].extract_text()
        assert "Stream 1" in result_doc.pages[2].extract_text()
        assert "Stream 2" in result_doc.pages[3].extract_text()

    def test_concatenate_disposed_object_raises(self, tmp_path):
        """concatenate raises error when editor is disposed."""
        first = tmp_path / "first.pdf"
        second = tmp_path / "second.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First", 72, 700)
            doc.save(first)

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Second", 72, 700)
            doc.save(second)

        editor = PdfFileEditor()
        editor.dispose()

        result = editor.concatenate(str(first), str(second), str(tmp_path / "output.pdf"))

        assert result is False
        assert editor.last_exception is not None
        assert "disposed" in str(editor.last_exception).lower()

    def test_concatenate_invalid_signature_raises_type_error(self, tmp_path):
        """concatenate raises TypeError for unknown argument signatures."""
        first = tmp_path / "first.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First", 72, 700)
            doc.save(first)

        editor = PdfFileEditor()

        # Too few arguments - single file path (no output)
        with pytest.raises(TypeError, match="concatenate\\(\\) received an unsupported signature"):
            editor.concatenate(str(first))

        # Too many arguments (5 files) - error shows actual count, not expected
        with pytest.raises(TypeError, match="concatenate\\(\\) received an unsupported signature"):
            editor.concatenate(
                str(first), str(first), str(first), str(first), str(first)
            )

        # Wrong types (all integers)
        with pytest.raises(TypeError, match="concatenate\\(\\) received an unsupported signature"):
            editor.concatenate(123, 456, 789)

    def test_concatenate_nonexistent_file_returns_false(self, tmp_path):
        """concatenate returns False and sets last_exception for nonexistent files."""
        editor = PdfFileEditor()
        result = editor.concatenate(
            str(tmp_path / "nonexistent.pdf"),
            str(tmp_path / "nonexistent.pdf"),
            str(tmp_path / "output.pdf"),
        )

        assert result is False
        assert editor.last_exception is not None

    def test_try_concatenate_uses_new_concatenate(self, tmp_path):
        """try_concatenate delegates to the new concatenate implementation."""
        first = tmp_path / "first.pdf"
        second = tmp_path / "second.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First", 72, 700)
            doc.save(first)

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Second", 72, 700)
            doc.save(second)

        editor = PdfFileEditor()
        result = editor.try_concatenate(str(first), str(second), str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 2
            assert "First" in doc.pages[1].extract_text()
            assert "Second" in doc.pages[2].extract_text()

    def test_concatenate_single_file(self, tmp_path):
        """concatenate(src, dest) copies single file to destination."""
        source = tmp_path / "source.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Single file content", 72, 700)
            doc.save(source)

        editor = PdfFileEditor()
        result = editor.concatenate(str(source), str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 1
            assert "Single file content" in doc.pages[1].extract_text()

    def test_concatenate_single_stream(self, tmp_path):
        """concatenate(input_stream, output_stream) copies single stream to output."""
        source_bytes = _pdf_with_text("Single stream content")
        input_stream = io.BytesIO(source_bytes)
        output_stream = io.BytesIO()

        editor = PdfFileEditor()
        result = editor.concatenate(input_stream, output_stream)

        assert result is True

        output_stream.seek(0)
        result_doc = Document(output_stream.read())
        assert result_doc.page_count == 1
        assert "Single stream content" in result_doc.pages[1].extract_text()

    def test_concatenate_single_path_object(self, tmp_path):
        """concatenate(src, dest) works with pathlib.Path objects."""
        import pathlib

        source = tmp_path / "source.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Path object content", 72, 700)
            doc.save(source)

        editor = PdfFileEditor()
        result = editor.concatenate(pathlib.Path(source), pathlib.Path(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 1
            assert "Path object content" in doc.pages[1].extract_text()

    def test_concatenate_keyword_args(self, tmp_path):
        """concatenate(inputs=..., output=...) works with keyword arguments."""
        files = []
        for i in range(2):
            f = tmp_path / f"kw_file{i}.pdf"
            with Document() as doc:
                page = doc.pages.add()
                page.add_text(f"Keyword arg file {i}", 72, 700)
                doc.save(f)
            files.append(str(f))

        output = tmp_path / "kw_output.pdf"
        editor = PdfFileEditor()
        result = editor.concatenate(inputs=files, output=str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 2
            assert "Keyword arg file 0" in doc.pages[1].extract_text()
            assert "Keyword arg file 1" in doc.pages[2].extract_text()

    def test_concatenate_keyword_args_single_file(self, tmp_path):
        """concatenate(inputs=[single], output=...) works with one file."""
        source = tmp_path / "single.pdf"
        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Single file via keyword", 72, 700)
            doc.save(source)

        output = tmp_path / "kw_single_output.pdf"
        editor = PdfFileEditor()
        result = editor.concatenate(inputs=[str(source)], output=str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 1
            assert "Single file via keyword" in doc.pages[1].extract_text()

    def test_concatenate_keyword_args_missing_output_raises(self, tmp_path):
        """concatenate(inputs=...) without output raises TypeError."""
        editor = PdfFileEditor()
        with pytest.raises(TypeError, match="requires both 'inputs' and 'output'"):
            editor.concatenate(inputs=["a.pdf"])

    def test_concatenate_keyword_args_missing_inputs_raises(self, tmp_path):
        """concatenate(output=...) without inputs raises TypeError."""
        editor = PdfFileEditor()
        with pytest.raises(TypeError, match="requires both 'inputs' and 'output'"):
            editor.concatenate(output="output.pdf")

    def test_concatenate_cannot_mix_positional_and_keyword_args(self, tmp_path):
        """concatenate raises TypeError when positional and keyword args are mixed."""
        source = tmp_path / "source.pdf"
        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Source", 72, 700)
            doc.save(source)

        editor = PdfFileEditor()
        with pytest.raises(TypeError, match="cannot mix positional and keyword arguments"):
            editor.concatenate(str(source), "b.pdf", inputs=["c.pdf"], output="out.pdf")

    def test_concatenate_keyword_args_empty_inputs_raises(self, tmp_path):
        """concatenate(inputs=[], output=...) raises ValueError for empty inputs list."""
        editor = PdfFileEditor()
        with pytest.raises(ValueError, match="inputs list cannot be empty"):
            editor.concatenate(inputs=[], output="out.pdf")

    def test_try_concatenate_list_of_files(self, tmp_path):
        """try_concatenate(inputs: list[str], output) works (Aspose.NET compatibility)."""
        files = []
        for i in range(3):
            f = tmp_path / f"file{i}.pdf"
            with Document() as doc:
                page = doc.pages.add()
                page.add_text(f"Page {i}", 72, 700)
                doc.save(f)
            files.append(str(f))

        output = tmp_path / "output.pdf"
        editor = PdfFileEditor()
        result = editor.try_concatenate(files, str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 3
            assert "Page 0" in doc.pages[1].extract_text()
            assert "Page 1" in doc.pages[2].extract_text()
            assert "Page 2" in doc.pages[3].extract_text()

    def test_try_concatenate_two_files(self, tmp_path):
        """try_concatenate(first, second, output) still works."""
        first = tmp_path / "first.pdf"
        second = tmp_path / "second.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First page", 72, 700)
            doc.save(first)

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Second page", 72, 700)
            doc.save(second)

        editor = PdfFileEditor()
        result = editor.try_concatenate(str(first), str(second), str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 2
            assert "First page" in doc.pages[1].extract_text()
            assert "Second page" in doc.pages[2].extract_text()

    def test_try_concatenate_single_file(self, tmp_path):
        """try_concatenate(src, dest) copies single file to destination."""
        source = tmp_path / "source.pdf"
        output = tmp_path / "output.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("Single file content", 72, 700)
            doc.save(source)

        editor = PdfFileEditor()
        result = editor.try_concatenate(str(source), str(output))

        assert result is True
        assert output.exists()

        with Document(output) as doc:
            assert doc.page_count == 1
            assert "Single file content" in doc.pages[1].extract_text()

    def test_try_concatenate_invalid_signature_raises_type_error(self, tmp_path):
        """try_concatenate raises TypeError for unknown argument signatures."""
        first = tmp_path / "first.pdf"

        with Document() as doc:
            page = doc.pages.add()
            page.add_text("First", 72, 700)
            doc.save(first)

        editor = PdfFileEditor()

        # Too few arguments - single file path (no output)
        with pytest.raises(TypeError):
            editor.try_concatenate(str(first))

        # Too many arguments (5 files)
        with pytest.raises(TypeError):
            editor.try_concatenate(
                str(first), str(first), str(first), str(first), str(first)
            )

        # Wrong types (all integers)
        with pytest.raises(TypeError):
            editor.try_concatenate(123, 456, 789)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
