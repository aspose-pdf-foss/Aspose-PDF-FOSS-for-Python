"""Tests for DocumentPrivilege and CryptoAlgorithm classes."""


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
