"""Tests for DocumentPrivilege and CryptoAlgorithm classes."""

import pytest

from aspose_pdf.document import Document as AsposeDocument
from aspose_pdf.facades import CryptoAlgorithm, DocumentPrivilege


class TestCryptoAlgorithm:
    """Tests for the CryptoAlgorithm enum class."""

    def test_crypto_algorithm_values(self) -> None:
        """CryptoAlgorithm has all expected values."""
        assert CryptoAlgorithm.RC4x40 == "RC4-40"
        assert CryptoAlgorithm.RC4x128 == "RC4"
        assert CryptoAlgorithm.AESx128 == "AES-128"
        assert CryptoAlgorithm.AESx256 == "AES-256"
        assert CryptoAlgorithm.Custom == "Custom"


class TestDocumentPrivilege:
    """Tests for the DocumentPrivilege class."""

    def test_initialization(self) -> None:
        """DocumentPrivilege initializes with allow_screen_readers=False."""
        priv = DocumentPrivilege()
        assert priv.allow_screen_readers is False

    def test_allow_screen_readers_property(self) -> None:
        """allow_screen_readers can be read and written."""
        priv = DocumentPrivilege()
        priv.allow_screen_readers = True
        assert priv.allow_screen_readers is True
        priv.allow_screen_readers = False
        assert priv.allow_screen_readers is False

    def test_allow_all_class_attribute(self) -> None:
        """allow_all is a class attribute that returns a DocumentPrivilege."""
        assert isinstance(DocumentPrivilege.allow_all, DocumentPrivilege)
        # allow_all grants all permissions; allow_screen_readers is not relevant
        # for allow_all since it always returns Permissions.all()
        assert DocumentPrivilege.allow_all.allow_screen_readers is False

    def test_forbid_all_class_attribute(self) -> None:
        """forbid_all is a class attribute that returns a DocumentPrivilege."""
        assert isinstance(DocumentPrivilege.forbid_all, DocumentPrivilege)
        assert DocumentPrivilege.forbid_all.allow_screen_readers is False

    def test_forbid_all_with_screen_readers(self) -> None:
        """forbid_all can have screen readers enabled."""
        priv = DocumentPrivilege.forbid_all
        priv.allow_screen_readers = True
        assert priv.allow_screen_readers is True

    def test_allow_all_permissions(self) -> None:
        """allow_all privilege grants all permissions."""
        priv = DocumentPrivilege.allow_all
        perms = priv._get_permissions()
        # allow_all should grant all permissions including print, modify, copy, etc.
        assert perms.can_print is True
        assert perms.can_modify is True
        assert perms.can_copy is True
        assert perms.can_annotate is True

    def test_forbid_all_permissions(self) -> None:
        """forbid_all privilege denies all permissions except accessibility."""
        priv = DocumentPrivilege.forbid_all
        perms = priv._get_permissions()
        # forbid_all should deny print, modify, copy, annotate
        assert perms.can_print is False
        assert perms.can_modify is False
        assert perms.can_copy is False
        assert perms.can_annotate is False
        # But accessibility (screen readers) should be allowed
        assert perms.can_extract_for_accessibility is True

    def test_forbid_all_with_screen_readers_permissions(self) -> None:
        """forbid_all with screen_readers allows accessibility."""
        priv = DocumentPrivilege.forbid_all
        priv.allow_screen_readers = True
        perms = priv._get_permissions()
        # Accessibility should be allowed
        assert perms.can_extract_for_accessibility is True
        # But other permissions should be denied
        assert perms.can_print is False
        assert perms.can_modify is False
        assert perms.can_copy is False


class TestEncryptWithDocumentPrivilege:
    """Tests for Document.encrypt() with DocumentPrivilege."""

    def test_encrypt_with_allow_all_privilege(self, tmp_path) -> None:
        """Document.encrypt() accepts DocumentPrivilege.allow_all."""
        # Create a minimal PDF
        from aspose_pdf.document import Document as AsposeDocument
        doc = AsposeDocument()
        doc.pages.add()
        output = tmp_path / "encrypted.pdf"
        doc.encrypt(
            "userpassword",
            "ownerpassword",
            DocumentPrivilege.allow_all,
            "RC4",
            False,
        )
        doc.save(str(output))
        assert output.exists()

    def test_encrypt_with_forbid_all_privilege(self, tmp_path) -> None:
        """Document.encrypt() accepts DocumentPrivilege.forbid_all."""
        doc = AsposeDocument()
        doc.pages.add()
        output = tmp_path / "encrypted.pdf"
        doc.encrypt(
            "userpassword",
            "ownerpassword",
            DocumentPrivilege.forbid_all,
            "RC4",
            False,
        )
        doc.save(str(output))
        assert output.exists()

    def test_encrypt_with_forbid_all_screen_readers(self, tmp_path) -> None:
        """Document.encrypt() accepts DocumentPrivilege with allow_screen_readers."""
        doc = AsposeDocument()
        doc.pages.add()
        output = tmp_path / "encrypted.pdf"
        priv = DocumentPrivilege.forbid_all
        priv.allow_screen_readers = True
        doc.encrypt(
            "userpassword",
            "ownerpassword",
            priv,
            "RC4",
            False,
        )
        doc.save(str(output))
        assert output.exists()

    def test_encrypt_with_crypto_algorithm_enum(self, tmp_path) -> None:
        """Document.encrypt() accepts CryptoAlgorithm enum."""
        doc = AsposeDocument()
        doc.pages.add()
        output = tmp_path / "encrypted.pdf"
        doc.encrypt(
            "userpassword",
            "ownerpassword",
            DocumentPrivilege.allow_all,
            CryptoAlgorithm.RC4x128,
            False,
        )
        doc.save(str(output))
        assert output.exists()

    def test_encrypt_preserves_permissions(self, tmp_path) -> None:
        """Permissions are preserved when using DocumentPrivilege."""
        doc = AsposeDocument()
        doc.pages.add()
        output = tmp_path / "encrypted.pdf"
        doc.encrypt(
            "userpassword",
            "ownerpassword",
            DocumentPrivilege.allow_all,
            "RC4",
            False,
        )
        doc.save(str(output))

        # Reopen with owner password (when both user and owner passwords are set,
        # the owner password can open the document)
        doc2 = AsposeDocument(str(output), "ownerpassword")
        # Should have all permissions (Permissions.all() = -4)
        assert int(doc2.permissions) == -4


class TestDocumentPrivilegePermissionProperties:
    """Tests for DocumentPrivilege permission properties based on actual document permissions."""

    def test_from_permissions_allows_print(self) -> None:
        """allow_print reflects the wrapped permissions."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("print")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.allow_print is False

    def test_from_permissions_denies_copy(self) -> None:
        """allow_copy reflects the wrapped permissions."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("copy")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.allow_copy is False

    def test_from_permissions_denies_modify(self) -> None:
        """allow_modify_contents reflects the wrapped permissions."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("modify")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.allow_modify_contents is False

    def test_from_permissions_allows_assembly(self) -> None:
        """allow_assembly reflects the wrapped permissions."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("assemble")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.allow_assembly is False

    def test_from_permissions_allows_screen_readers(self) -> None:
        """allow_screen_readers reflects the wrapped permissions."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("accessibility")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.allow_screen_readers is False

    def test_from_permissions_with_allow_all(self) -> None:
        """allow_print is True when permissions are from allow_all."""
        from aspose_pdf.permissions import Permissions
        priv = DocumentPrivilege.from_permissions(Permissions.all())
        assert priv.allow_print is True
        assert priv.allow_copy is True
        assert priv.allow_modify_contents is True
        assert priv.allow_assembly is True

    def test_from_permissions_with_allow_degraded_printing(self) -> None:
        """allow_degraded_printing reflects the wrapped permissions."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("print")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.allow_degraded_printing is False


class TestPdfFileInfoGetDocumentPrivilege:
    """Tests for PdfFileInfo.get_document_privilege()."""

    def test_get_document_privilege_returns_document_privilege(self, tmp_path) -> None:
        """get_document_privilege returns a DocumentPrivilege instance."""
        from aspose_pdf.facades import PdfFileInfo
        from aspose_pdf.permissions import Permissions

        doc = AsposeDocument()
        doc.pages.add()
        doc.encrypt("user", "owner", Permissions.denying("copy"))
        output = tmp_path / "encrypted.pdf"
        doc.save(str(output))

        pdf_info = PdfFileInfo(str(output), "owner")
        privileges = pdf_info.get_document_privilege()

        assert isinstance(privileges, DocumentPrivilege)

    def test_get_document_privilege_denied_permissions(self, tmp_path) -> None:
        """get_document_privilege reflects denied permissions."""
        from aspose_pdf.facades import PdfFileInfo
        from aspose_pdf.permissions import Permissions

        doc = AsposeDocument()
        doc.pages.add()
        doc.encrypt("user", "owner", Permissions.denying("copy", "modify"))
        output = tmp_path / "encrypted.pdf"
        doc.save(str(output))

        pdf_info = PdfFileInfo(str(output), "owner")
        privileges = pdf_info.get_document_privilege()

        assert privileges.allow_copy is False
        assert privileges.allow_modify_contents is False

    def test_get_document_privilege_allowed_permissions(self, tmp_path) -> None:
        """get_document_privilege reflects allowed permissions."""
        from aspose_pdf.facades import PdfFileInfo
        from aspose_pdf.permissions import Permissions

        doc = AsposeDocument()
        doc.pages.add()
        doc.encrypt("user", "owner", Permissions.denying("copy"))
        output = tmp_path / "encrypted.pdf"
        doc.save(str(output))

        pdf_info = PdfFileInfo(str(output), "owner")
        privileges = pdf_info.get_document_privilege()

        # print and assembly should be allowed
        assert privileges.allow_print is True
        assert privileges.allow_assembly is True

    def test_get_document_privilege_unencrypted(self, tmp_path) -> None:
        """get_document_privilege returns all permissions for unencrypted document."""
        from aspose_pdf.facades import PdfFileInfo

        doc = AsposeDocument()
        doc.pages.add()
        output = tmp_path / "unencrypted.pdf"
        doc.save(str(output))

        pdf_info = PdfFileInfo(str(output))
        privileges = pdf_info.get_document_privilege()

        # Unencrypted documents have all permissions
        assert privileges.allow_print is True
        assert privileges.allow_copy is True
        assert privileges.allow_modify_contents is True
        assert privileges.allow_assembly is True

    def test_get_document_privilege_disposed_raises(self, tmp_path) -> None:
        """get_document_privilege raises when facade is disposed."""
        from aspose_pdf.exceptions import AsposePdfException
        from aspose_pdf.facades import PdfFileInfo

        doc = AsposeDocument()
        doc.pages.add()
        output = tmp_path / "test.pdf"
        doc.save(str(output))

        pdf_info = PdfFileInfo(str(output))
        pdf_info.dispose()

        with pytest.raises(AsposePdfException):
            pdf_info.get_document_privilege()


class TestDocumentPrivilegeAliases:
    """Tests for DocumentPrivilege alias properties."""

    def test_degraded_printing_alias(self) -> None:
        """degraded_printing is an alias for allow_degraded_printing."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("print")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.degraded_printing == priv.allow_degraded_printing

    def test_print_alias(self) -> None:
        """print is an alias for allow_print."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("print")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.print == priv.allow_print

    def test_copy_alias(self) -> None:
        """copy is an alias for allow_copy."""
        from aspose_pdf.permissions import Permissions
        perms = Permissions.denying("copy")
        priv = DocumentPrivilege.from_permissions(perms)
        assert priv.copy == priv.allow_copy


class TestSmokeImports:
    """Smoke tests for imports."""

    def test_import_crypto_algorithm(self) -> None:
        """CryptoAlgorithm can be imported."""
        from aspose_pdf.facades import CryptoAlgorithm
        assert CryptoAlgorithm is not None

    def test_import_document_privilege(self) -> None:
        """DocumentPrivilege can be imported."""
        from aspose_pdf.facades import DocumentPrivilege
        assert DocumentPrivilege is not None

    def test_import_via_main_package(self) -> None:
        """Both classes can be imported from aspose_pdf."""
        from aspose_pdf import CryptoAlgorithm, DocumentPrivilege
        assert CryptoAlgorithm is not None
        assert DocumentPrivilege is not None


class TestDocumentPrivilegeSetters:
    """Tests for DocumentPrivilege permission setters."""

    def test_allow_print_setter(self) -> None:
        """allow_print can be set to True or False."""
        priv = DocumentPrivilege()
        priv.allow_print = True
        assert priv.allow_print is True
        priv.allow_print = False
        assert priv.allow_print is False

    def test_allow_copy_setter(self) -> None:
        """allow_copy can be set to True or False."""
        priv = DocumentPrivilege()
        priv.allow_copy = True
        assert priv.allow_copy is True
        priv.allow_copy = False
        assert priv.allow_copy is False

    def test_allow_modify_contents_setter(self) -> None:
        """allow_modify_contents can be set to True or False."""
        priv = DocumentPrivilege()
        priv.allow_modify_contents = True
        assert priv.allow_modify_contents is True
        priv.allow_modify_contents = False
        assert priv.allow_modify_contents is False

    def test_allow_degraded_printing_setter(self) -> None:
        """allow_degraded_printing can be set (same as allow_print)."""
        priv = DocumentPrivilege()
        priv.allow_degraded_printing = True
        assert priv.allow_degraded_printing is True
        assert priv.allow_print is True  # They share the same underlying flag
        priv.allow_degraded_printing = False
        assert priv.allow_degraded_printing is False

    def test_screen_readers_setter_with_permission_overrides(self) -> None:
        """Setting allow_screen_readers doesn't clear permission overrides."""
        priv = DocumentPrivilege()
        priv.allow_print = True
        priv.allow_copy = False
        # This should work - allow_screen_readers is already settable
        priv.allow_screen_readers = True
        assert priv.allow_screen_readers is True
        # When screen readers are enabled AND there are overrides, overrides take precedence
        perms = priv._get_permissions()
        # print is overridden to True, so it should be True even with screen_readers mode
        assert perms.can_print is True

    def test_setters_apply_to_get_permissions(self) -> None:
        """Permission changes affect what _get_permissions() returns."""
        priv = DocumentPrivilege()
        priv.allow_print = True
        priv.allow_copy = False
        priv.allow_modify_contents = True

        perms = priv._get_permissions()
        assert perms.can_print is True
        assert perms.can_copy is False
        assert perms.can_modify is True

    def test_multiple_permissions_setter(self) -> None:
        """Multiple permission setters can be combined."""
        priv = DocumentPrivilege()
        priv.allow_print = True
        priv.allow_copy = True
        priv.allow_modify_contents = True

        perms = priv._get_permissions()
        # All permissions should be allowed
        assert perms.can_print is True
        assert perms.can_copy is True
        assert perms.can_modify is True

    def test_alias_setters_work(self) -> None:
        """Aliases like print, copy, modify_contents can be set."""
        priv = DocumentPrivilege()
        priv.print = True
        assert priv.print is True
        assert priv.allow_print is True

        priv.copy = False
        assert priv.copy is False
        assert priv.allow_copy is False

        priv.modify_contents = True
        assert priv.modify_contents is True
        assert priv.allow_modify_contents is True
