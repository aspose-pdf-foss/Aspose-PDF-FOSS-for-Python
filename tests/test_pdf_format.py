"""PdfFormat enum and Document.validate() with format parameter.

This module tests the PdfFormat enumeration and the overloaded
Document.validate() method that accepts a format parameter for API
compatibility with Aspose.PDF for Python via .NET.
"""


import pytest

from aspose_pdf import Document, PdfFormat
from aspose_pdf.exceptions import AsposePdfException


class TestPdfFormatEnum:
    """Tests for the PdfFormat enumeration."""

    def test_pdf_format_is_importable(self):
        """PdfFormat can be imported from aspose_pdf."""
        assert PdfFormat is not None

    def test_pdf_format_has_pdf_a_values(self):
        """PdfFormat includes all PDF/A conformance levels."""
        assert hasattr(PdfFormat, "PDF_A_1A")
        assert hasattr(PdfFormat, "PDF_A_1B")
        assert hasattr(PdfFormat, "PDF_A_2A")
        assert hasattr(PdfFormat, "PDF_A_3A")
        assert hasattr(PdfFormat, "PDF_A_2B")
        assert hasattr(PdfFormat, "PDF_A_2U")
        assert hasattr(PdfFormat, "PDF_A_3B")
        assert hasattr(PdfFormat, "PDF_A_3U")
        assert hasattr(PdfFormat, "PDF_A_4")
        assert hasattr(PdfFormat, "PDF_A_4E")
        assert hasattr(PdfFormat, "PDF_A_4F")

    def test_pdf_format_has_pdf_ua_values(self):
        """PdfFormat includes PDF/UA values."""
        assert hasattr(PdfFormat, "PDF_UA_1")

    def test_pdf_format_has_pdf_x_values(self):
        """PdfFormat includes PDF/X conformance levels."""
        assert hasattr(PdfFormat, "PDF_X_1A_2001")
        assert hasattr(PdfFormat, "PDF_X_1A")
        assert hasattr(PdfFormat, "PDF_X_3")
        assert hasattr(PdfFormat, "PDF_X_4")

    def test_pdf_format_has_zugferd(self):
        """PdfFormat includes ZUGFeRD format."""
        assert hasattr(PdfFormat, "ZUGFeRD")

    def test_pdf_format_has_version_values(self):
        """PdfFormat includes PDF version values."""
        assert hasattr(PdfFormat, "v_1_0")
        assert hasattr(PdfFormat, "v_1_1")
        assert hasattr(PdfFormat, "v_1_2")
        assert hasattr(PdfFormat, "v_1_3")
        assert hasattr(PdfFormat, "v_1_4")
        assert hasattr(PdfFormat, "v_1_5")
        assert hasattr(PdfFormat, "v_1_6")
        assert hasattr(PdfFormat, "v_1_7")
        assert hasattr(PdfFormat, "v_2_0")

    def test_pdf_format_values_match_specification(self):
        """PdfFormat values match the documented format strings."""
        # PDF/A values
        assert PdfFormat.PDF_A_1A.value == "PDF/A-1a"
        assert PdfFormat.PDF_A_1B.value == "PDF/A-1b"
        assert PdfFormat.PDF_A_2A.value == "PDF/A-2a"
        assert PdfFormat.PDF_A_3A.value == "PDF/A-3a"
        assert PdfFormat.PDF_A_2B.value == "PDF/A-2b"
        assert PdfFormat.PDF_A_2U.value == "PDF/A-2u"
        assert PdfFormat.PDF_A_3B.value == "PDF/A-3b"
        assert PdfFormat.PDF_A_3U.value == "PDF/A-3u"
        assert PdfFormat.PDF_A_4.value == "PDF/A-4"
        assert PdfFormat.PDF_A_4E.value == "PDF/A-4e"
        assert PdfFormat.PDF_A_4F.value == "PDF/A-4f"

        # PDF/UA
        assert PdfFormat.PDF_UA_1.value == "PDF/UA-1"

        # PDF/X values
        assert PdfFormat.PDF_X_1A_2001.value == "PDF/X-1a:2001"
        assert PdfFormat.PDF_X_1A.value == "PDF/X-1a:2003"
        assert PdfFormat.PDF_X_3.value == "PDF/X-3:2003"
        assert PdfFormat.PDF_X_4.value == "PDF/X-4"

        # ZUGFeRD
        assert PdfFormat.ZUGFeRD.value == "ZUGFeRD"

        # Version values
        assert PdfFormat.v_1_0.value == "1.0"
        assert PdfFormat.v_1_1.value == "1.1"
        assert PdfFormat.v_1_2.value == "1.2"
        assert PdfFormat.v_1_3.value == "1.3"
        assert PdfFormat.v_1_4.value == "1.4"
        assert PdfFormat.v_1_5.value == "1.5"
        assert PdfFormat.v_1_6.value == "1.6"
        assert PdfFormat.v_1_7.value == "1.7"
        assert PdfFormat.v_2_0.value == "2.0"


class TestDocumentValidateWithFormat:
    """Tests for Document.validate() with format parameter."""

    def _make_simple_document(self) -> Document:
        """Create a simple PDF document for testing."""
        doc = Document()
        page = doc.pages.add()
        page.add_text("Test content", 60, 700, font_size=14)
        return doc

    def test_validate_with_no_args_works(self):
        """Document.validate() without args performs basic validation."""
        doc = self._make_simple_document()
        result = doc.validate()
        assert isinstance(result, bool)
        # Basic PDF should validate
        assert result is True

    def test_validate_with_pdf_ua_1_enum(self):
        """Document.validate() accepts PdfFormat.PDF_UA_1 enum."""
        doc = self._make_simple_document()
        result = doc.validate(PdfFormat.PDF_UA_1)
        assert isinstance(result, bool)
        # Simple document without structure is not PDF/UA compliant
        assert result is False

    def test_validate_with_pdf_ua_1_string(self):
        """Document.validate() accepts 'PDF/UA-1' string."""
        doc = self._make_simple_document()
        result = doc.validate("PDF/UA-1")
        assert isinstance(result, bool)
        assert result is False

    def test_validate_with_pdf_a_1b_enum(self):
        """Document.validate() accepts PdfFormat.PDF_A_1B enum."""
        doc = self._make_simple_document()
        result = doc.validate(PdfFormat.PDF_A_1B)
        assert isinstance(result, bool)
        # Simple document without PDF/A requirements is not compliant
        assert result is False

    def test_validate_with_pdf_a_1b_string(self):
        """Document.validate() accepts 'PDF/A-1b' string."""
        doc = self._make_simple_document()
        result = doc.validate("PDF/A-1b")
        assert isinstance(result, bool)
        assert result is False

    def test_validate_with_pdf_x_4_enum(self):
        """Document.validate() accepts PdfFormat.PDF_X_4 enum."""
        doc = self._make_simple_document()
        result = doc.validate(PdfFormat.PDF_X_4)
        assert isinstance(result, bool)
        # Simple document without PDF/X requirements is not compliant
        assert result is False

    def test_validate_with_pdf_x_4_string(self):
        """Document.validate() accepts 'PDF/X-4' string."""
        doc = self._make_simple_document()
        result = doc.validate("PDF/X-4")
        assert isinstance(result, bool)
        assert result is False

    def test_validate_with_zugferd_string(self):
        """Document.validate() accepts 'ZUGFeRD' string."""
        doc = self._make_simple_document()
        result = doc.validate("ZUGFeRD")
        # ZUGFeRD is based on PDF/A-3, and basic documents fail PDF/A-3b validation
        assert isinstance(result, bool)
        # ZUGFeRD (via PDF/A-3b) is False for simple documents without PDF/A compliance
        assert result is False

    def test_validate_with_pdf_a_4_enum(self):
        """Document.validate() accepts PdfFormat.PDF_A_4 enum."""
        doc = self._make_simple_document()
        result = doc.validate(PdfFormat.PDF_A_4)
        assert isinstance(result, bool)
        assert result is False

    def test_validate_with_pdf_a_4e_string(self):
        """Document.validate() accepts 'PDF/A-4e' string."""
        doc = self._make_simple_document()
        result = doc.validate("PDF/A-4e")
        assert isinstance(result, bool)
        assert result is False

    def test_validate_with_pdf_a_4f_string(self):
        """Document.validate() accepts 'PDF/A-4f' string."""
        doc = self._make_simple_document()
        result = doc.validate("PDF/A-4f")
        assert isinstance(result, bool)
        assert result is False

    def test_validate_with_unrecognized_version_string_raises_error(self):
        """Document.validate() raises ValueError for unrecognized version strings."""
        doc = self._make_simple_document()
        with pytest.raises(ValueError, match=r"Unknown PDF format: '1\.4'"):
            doc.validate("1.4")
        with pytest.raises(ValueError, match=r"Unknown PDF format: '2\.0'"):
            doc.validate("2.0")

    def test_validate_with_enum_is_same_as_method_call(self):
        """Using PdfFormat enum produces same result as method call."""
        doc = self._make_simple_document()

        # PDF/UA
        enum_result = doc.validate(PdfFormat.PDF_UA_1)
        string_result = doc.validate("PDF/UA-1")
        assert enum_result == string_result

        # PDF/A
        enum_result = doc.validate(PdfFormat.PDF_A_1B)
        string_result = doc.validate("PDF/A-1b")
        assert enum_result == string_result

        # PDF/X
        enum_result = doc.validate(PdfFormat.PDF_X_4)
        string_result = doc.validate("PDF/X-4")
        assert enum_result == string_result

    def test_validate_pdf_a_delegates_to_validate_pdfa(self):
        """PDF/A format validation delegates to validate_pdfa()."""
        doc = self._make_simple_document()
        result = doc.validate(PdfFormat.PDF_A_1B)

        # The result should match what validate_pdfa returns
        expected = doc.validate_pdfa("1b")
        assert result == expected.is_valid

    def test_validate_pdf_ua_delegates_to_validate_pdfua(self):
        """PDF/UA format validation delegates to validate_pdfua()."""
        doc = self._make_simple_document()
        result = doc.validate(PdfFormat.PDF_UA_1)

        # The result should match what validate_pdfua returns
        expected = doc.validate_pdfua(part=1)
        assert result == expected.is_valid

    def test_validate_pdf_x_delegates_to_validate_pdfx(self):
        """PDF/X format validation delegates to validate_pdfx()."""
        doc = self._make_simple_document()
        result = doc.validate(PdfFormat.PDF_X_4)

        # The result should match what validate_pdfx returns
        expected = doc.validate_pdfx("PDF/X-4")
        assert result == expected.is_valid

    def test_validate_with_pdf_ua_2_string(self):
        """Document.validate() accepts 'PDF/UA-2' string and uses part=2."""
        doc = self._make_simple_document()
        result = doc.validate("PDF/UA-2")
        assert isinstance(result, bool)
        # Simple document is not PDF/UA-2 compliant
        assert result is False


class TestDocumentValidateBackwardCompatibility:
    """Tests that the original validate() method still works."""

    def test_validate_without_args_returns_bool(self):
        """Document.validate() without args returns a boolean."""
        doc = Document()
        page = doc.pages.add()
        page.add_text("Test", 60, 700, font_size=14)
        result = doc.validate()
        assert isinstance(result, bool)

    def test_validate_with_disposed_document_raises_exception(self):
        """Document.validate() raises AsposePdfException for disposed document."""
        doc = Document()
        page = doc.pages.add()
        page.add_text("Test", 60, 700, font_size=14)
        doc.dispose()
        with pytest.raises(AsposePdfException, match="Document has been disposed"):
            doc.validate()


class TestDocumentValidateLogfile:
    """Tests for Document.validate() logfile parameter handling."""

    def _make_simple_document(self) -> Document:
        """Create a simple PDF document for testing."""
        doc = Document()
        page = doc.pages.add()
        page.add_text("Test content", 60, 700, font_size=14)
        return doc

    def test_validate_with_logfile_and_format(self):
        """Document.validate() accepts logfile path and format."""
        doc = self._make_simple_document()
        # This simulates .NET API: validate(logfile, format)
        result = doc.validate("log.txt", PdfFormat.PDF_UA_1)
        assert isinstance(result, bool)
        # Simple document without structure is not PDF/UA compliant
        assert result is False

    def test_validate_with_path_object_and_format(self):
        """Document.validate() accepts Path object and format."""
        from pathlib import Path
        doc = self._make_simple_document()
        # This simulates .NET API: validate(logfile, format)
        result = doc.validate(Path("log.txt"), PdfFormat.PDF_A_1B)
        assert isinstance(result, bool)
        # Simple document without PDF/A requirements is not compliant
        assert result is False

    def test_validate_with_file_object_and_format(self):
        """Document.validate() accepts file object and format."""
        import io
        doc = self._make_simple_document()
        logfile = io.StringIO()
        # This simulates .NET API: validate(logfile, format)
        result = doc.validate(logfile, PdfFormat.PDF_X_4)
        assert isinstance(result, bool)
        # Simple document without PDF/X requirements is not compliant
        assert result is False

    def test_validate_with_pathlib_path_as_logfile(self):
        """Path objects are treated as logfile, format is handled separately."""
        from pathlib import Path
        doc = self._make_simple_document()
        # Path object should be treated as logfile, format must be specified separately
        # When format is None, basic validation is performed
        result = doc.validate(Path("some_path"))
        assert isinstance(result, bool)
        assert result is True  # Basic PDF validation passes for simple documents

    def test_validate_python_style_call_with_enum(self):
        """Python-style call: validate(PdfFormat.PDF_UA_1)."""
        doc = self._make_simple_document()
        # This is the Python way: validate(format)
        result = doc.validate(PdfFormat.PDF_UA_1)
        assert isinstance(result, bool)
        assert result is False

    def test_validate_python_style_call_with_string(self):
        """Python-style call: validate('PDF/UA-1')."""
        doc = self._make_simple_document()
        # This is the Python way: validate(format)
        result = doc.validate("PDF/UA-1")
        assert isinstance(result, bool)
        assert result is False
