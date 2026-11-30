"""PDF format enumeration for validation and conversion targets.

This module provides :class:`PdfFormat`, an enumeration of PDF standards
(conformance levels) that this library can validate against or convert to.
The values mirror those defined by Aspose.PDF for Python via .NET.
"""

from __future__ import annotations

from enum import Enum


class PdfFormat(str, Enum):  # noqa: UP042
    """The PDF conformance levels this library validates and converts to.

    The members are the canonical identifiers, so a value can be used wherever
    a format name is taken and prints as itself.

    The library supports the following formats:

    * PDF/A (ISO 19005 family) - long-term archiving
    * PDF/UA (ISO 14289) - universal accessibility
    * PDF/X (ISO 15930) - print exchange
    * ZUGFeRD - invoice data exchange
    * Standard PDF versions (1.0 through 2.0)
    """

    # PDF/A formats
    PDF_A_1A = "PDF/A-1a"
    PDF_A_1B = "PDF/A-1b"
    PDF_A_2A = "PDF/A-2a"
    PDF_A_3A = "PDF/A-3a"
    PDF_A_2B = "PDF/A-2b"
    PDF_A_2U = "PDF/A-2u"
    PDF_A_3B = "PDF/A-3b"
    PDF_A_3U = "PDF/A-3u"
    PDF_A_4 = "PDF/A-4"
    PDF_A_4E = "PDF/A-4e"
    PDF_A_4F = "PDF/A-4f"

    # Standard PDF versions
    v_1_0 = "1.0"
    v_1_1 = "1.1"
    v_1_2 = "1.2"
    v_1_3 = "1.3"
    v_1_4 = "1.4"
    v_1_5 = "1.5"
    v_1_6 = "1.6"
    v_1_7 = "1.7"
    v_2_0 = "2.0"

    # PDF/UA
    PDF_UA_1 = "PDF/UA-1"

    # PDF/X formats
    PDF_X_1A_2001 = "PDF/X-1a:2001"
    PDF_X_1A = "PDF/X-1a:2003"
    PDF_X_3 = "PDF/X-3:2003"
    PDF_X_4 = "PDF/X-4"

    # ZUGFeRD
    ZUGFeRD = "ZUGFeRD"
