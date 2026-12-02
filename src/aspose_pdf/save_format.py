"""Save format enumeration for document export.

This enumeration mirrors the SaveFormat enum from Aspose.PDF for Python via .NET
for API compatibility. Only PDF output is fully implemented; other formats are
either placeholders that raise UnsupportedFeatureException or map to PDF output.
"""

from __future__ import annotations

from enum import Enum

__all__ = ["SaveFormat"]


class SaveFormat(Enum):
    """Format for saving PDF documents.

    The following values are implemented:

    - :attr:`PDF` writes PDF (the default when no format is specified).
    - :attr:`None_` (Python name for the reference's ``None``) is an obsolete
      alias for PDF, retained for compatibility with Aspose.PDF for Python via .NET.

    The following values are API-compatibility placeholders and raise
    :class:`~aspose_pdf.exceptions.UnsupportedFeatureException` when passed to
    :meth:`aspose_pdf.Document.save`:

    - :attr:`Doc`, :attr:`DocX` - Word processing formats
    - :attr:`Xps` - XML Paper Specification
    - :attr:`Html`, :attr:`Markdown` - Web formats (use :meth:`~aspose_pdf.Document.save_as_html`
      or :meth:`~aspose_pdf.Document.save_as_markdown` instead)
    - :attr:`Svg` - Vector graphics (use :meth:`~aspose_pdf.Document.save_as_svg` instead)
    - :attr:`Xml`, :attr:`TeX`, :attr:`Excel`, :attr:`Epub`, :attr:`Pptx`,
      :attr:`Aps`, :attr:`PdfXml`, :attr:`Ps`, :attr:`Eps`, :attr:`MobiXml`,
      :attr:`None` - Not implemented

    For HTML, Markdown, and SVG exports, use :class:`~aspose_pdf.save_options.DocFormat`
    or the corresponding save-options objects.
    """

    PDF = "PDF"
    """Portable Document Format. This is the only format fully implemented."""

    None_ = "None"
    """Obsolete alias for PDF. Same effect as :attr:`PDF`, retained for compatibility.

    This is named ``None_`` in Python because ``None`` is a keyword.
    """

    # The following are placeholders for formats this library does not support.
    # They are defined to keep ported code importing, but raise on use.

    Doc = "Doc"
    """Word 97-2003 DOC format. Not implemented; saving raises."""

    Xps = "Xps"
    """XML Paper Specification. Not implemented; saving raises."""

    Html = "Html"
    """HTML format. Not implemented; saving raises.

    Use :meth:`~aspose_pdf.Document.save_as_html` instead.
    """

    Xml = "Xml"
    """XML format. Not implemented; saving raises."""

    TeX = "TeX"
    """LaTeX TeX format. Not implemented; saving raises."""

    DocX = "DocX"
    """Office Open XML DOCX format. Not implemented; saving raises."""

    Svg = "Svg"
    """Scalable Vector Graphics. Not implemented; saving raises.

    Use :meth:`~aspose_pdf.Document.save_as_svg` instead.
    """

    MOBI_XML = "MobiXml"
    """MobiXML format for e-books. Not implemented; saving raises."""

    MobiXml = MOBI_XML
    """Alias for :attr:`MOBI_XML`."""

    Excel = "Excel"
    """Microsoft Excel format. Not implemented; saving raises."""

    Epub = "Epub"
    """EPUB format for e-books. Not implemented; saving raises."""

    PPTX = "PPTX"
    """PowerPoint Open XML Presentation. Not implemented; saving raises."""

    Aps = "Aps"
    """APS XML file. Not implemented; saving raises."""

    PdfXml = "PdfXml"
    """Internal PDF document structure in XML format. Not implemented; saving raises."""

    Ps = "Ps"
    """PostScript format. Not implemented; saving raises."""

    Eps = "Eps"
    """Encapsulated PostScript format. Not implemented; saving raises."""

    Markdown = "Markdown"
    """Markdown format. Not implemented; saving raises.

    Use :meth:`~aspose_pdf.Document.save_as_markdown` instead.
    """
