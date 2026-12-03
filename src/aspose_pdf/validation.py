"""Signature validation options and results for PDF digital signatures.

This module provides:

- :class:`ValidationMode` - controls *how* certificates are checked (offline
  cryptographic verification vs. online OCSP/CRL lookup).
- :class:`ValidationMethod` - selects the signature format to validate
  (PKCS#7 or Long-Term Information Profile).
- :class:`ValidationStatus` - the outcome of a validation run.
- :class:`ValidationOptions` - bundles mode + method into a single config
  object passed to :meth:`~aspose_pdf.signature.PdfSignature.validate`.
- :class:`ValidationResult` - the structured result returned by
  :meth:`~aspose_pdf.signature.PdfSignature.validate`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ValidationMode(Enum):
    """Controls whether certificate revocation is checked via network."""

    OFFLINE = "offline"
    """Check integrity, certificates and requested embedded evidence offline.
    No network requests are made. This is the default.
    """

    ONLINE = "online"
    """Use HTTP OCSP/CRL lookups when a requested revocation check cannot
    be resolved using embedded evidence.
    """

    AUTO = "auto"
    """Use embedded revocation evidence first, then try HTTP when inconclusive."""


class ValidationMethod(Enum):
    """Selects the signature format / validation algorithm."""

    PKCS7 = "pkcs7"
    """Validate a standard PKCS#7 / CMS detached or attached signature."""

    LTIP = "ltip"
    """Long-Term Information Profile - validate embedded validation info (not
    yet fully implemented; falls back to PKCS#7 validation).
    """


class ValidationStatus(Enum):
    """Outcome of a :class:`ValidationResult`."""

    VALID = "valid"
    """The signature is cryptographically intact."""

    INVALID = "invalid"
    """The signature failed one or more validation checks."""

    UNKNOWN = "unknown"
    """Validation could not be completed (e.g. missing data)."""


class TrustStatus(Enum):
    """Outcome of building/validating the signer's certificate chain."""

    TRUSTED = "trusted"
    """A path was built to a configured (or system) trust anchor."""

    SELF_SIGNED = "self_signed"
    """The signer certificate is self-signed and no external anchor applies."""

    UNTRUSTED = "untrusted"
    """A complete chain was built but it does not terminate at a trust anchor."""

    BROKEN = "broken"
    """The chain is invalid (bad issuer signature, expired, or incomplete)."""


class RevocationStatus(Enum):
    """Certificate revocation outcome (OCSP/CRL)."""

    GOOD = "good"
    """The certificate was confirmed not revoked."""

    REVOKED = "revoked"
    """The certificate was found revoked."""

    UNKNOWN = "unknown"
    """Revocation could not be determined (no responder data / network)."""

    NOT_CHECKED = "not_checked"
    """Revocation checking was not requested."""


class PadesLevel(Enum):
    """PAdES baseline conformance level reached by a signature.

    Mirrors the ETSI EN 319 142 baseline levels (named *B-B*, *B-T*, *B-LT*,
    *B-LTA* in the standard).  Each level builds on the previous one:

    * :attr:`B`   - CAdES-BES baseline: the signed attributes carry an ESS
      ``signing-certificate-v2`` binding and the ``ETSI.CAdES.detached``
      ``/SubFilter``.
    * :attr:`T`   - B plus a trusted RFC 3161 signature timestamp or a verified
      document timestamp covering the signature's complete revision.
    * :attr:`LT`  - T plus embedded material sufficient to validate the signer
      and TSA paths and their revocation status offline.
    * :attr:`LTA` - LT plus a trusted document timestamp (``ETSI.RFC3161``)
      covering that validation material. Mere dictionary presence is not proof.

    This reports the profile established by the implemented checks, not formal
    ETSI conformance certification. Always inspect ``ValidationResult.status``
    as well: a valid baseline binding can accompany a failed timestamp check.
    """

    NONE = "none"
    """Not a PAdES/CAdES signature (a bare PKCS#7 approval signature)."""

    B = "B"
    T = "T"
    LT = "LT"
    LTA = "LTA"

    @property
    def baseline_name(self) -> str:
        """Return the ETSI baseline label (e.g. ``"B-LT"``)."""
        return "none" if self is PadesLevel.NONE else f"B-{self.value}"


class CertificationLevel(Enum):
    """DocMDP certification level of a signature.

    Mirrors the PDF ``/DocMDP`` transform-parameter ``/P`` values.
    """

    NOT_CERTIFIED = 0
    """An ordinary approval signature (no ``/DocMDP``)."""

    NO_CHANGES = 1
    """``P=1`` - no changes are permitted after signing."""

    FORM_FILLING = 2
    """``P=2`` - form filling and digital signatures are permitted."""

    FORM_FILLING_AND_ANNOTATIONS = 3
    """``P=3`` - also permits annotation creation/editing."""


@dataclass
class ValidationOptions:
    """Configuration for signature validation.

    Pass an instance of this class to
    :meth:`~aspose_pdf.signature.PdfSignature.validate` to customise the
    validation behaviour.

    Attributes
    ----------
    validation_mode:
        Determines whether certificate revocation is checked over the network.
        Defaults to :attr:`ValidationMode.OFFLINE`.
    validation_method:
        Selects the signature format to validate.
        Defaults to :attr:`ValidationMethod.PKCS7`.
    trusted_certificates:
        Trust anchors used for chain validation.  Each item may be a
        :class:`cryptography.x509.Certificate` or PEM/DER ``bytes``.  When
        empty, only ``allow_self_signed`` / ``use_system_trust`` apply.
    allow_self_signed:
        When ``True`` (default) a cryptographically intact self-signed
        signature is still reported ``VALID`` (flagged ``SELF_SIGNED``).
        This does not override explicit/system trust anchors or establish
        trust in a timestamp authority.
    check_revocation:
        When ``True`` perform OCSP/CRL revocation checking.  Offline this uses
        only revocation material embedded in the document; combined with
        :attr:`ValidationMode.ONLINE`/``AUTO`` it may fetch over the network.
        Every non-root certificate in the signer and TSA paths is checked;
        inconclusive evidence yields ``UNKNOWN``, not ``VALID``.
    check_timestamp:
        When ``True`` (default) verify an embedded RFC 3161 signature
        timestamp if present.
        The TSA must chain to an explicit/system anchor, have a critical
        timeStamping-only EKU and be valid at the token's time. An untrusted
        timestamp yields ``INVALID``. Disabling this option never uses a
        claimed CMS signing time to validate an expired certificate.
    use_system_trust:
        When ``True`` also consult the operating-system CA bundle as trust
        anchors (best effort, via the standard library).
    network_timeout:
        Socket timeout (seconds) for any opt-in online OCSP/CRL/TSA request.
    """

    validation_mode: ValidationMode = ValidationMode.OFFLINE
    validation_method: ValidationMethod = ValidationMethod.PKCS7
    trusted_certificates: list[Any] = field(default_factory=list)
    allow_self_signed: bool = True
    check_revocation: bool = False
    check_timestamp: bool = True
    use_system_trust: bool = False
    network_timeout: float = 10.0

    def to_dict(self) -> dict:
        """Return a plain-dict representation of the scalar options."""
        return {
            "validation_mode": self.validation_mode.value,
            "validation_method": self.validation_method.value,
            "allow_self_signed": self.allow_self_signed,
            "check_revocation": self.check_revocation,
            "check_timestamp": self.check_timestamp,
            "use_system_trust": self.use_system_trust,
            "network_timeout": self.network_timeout,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> ValidationOptions:
        """Construct a ValidationOptions instance from a dictionary.

        Unrecognized keys are ignored. Missing keys use constructor defaults.
        Raises TypeError if data is not a dictionary. Raises ValueError if
        validation_mode or validation_method cannot be converted to a valid
        enum member.
        """
        if not isinstance(data, dict):
            raise TypeError("data must be a dictionary")

        # Map known keys to constructor arguments, ignoring unknown keys
        kwargs: dict[str, object] = {}

        if "validation_mode" in data:
            value = data["validation_mode"]
            if isinstance(value, str):
                kwargs["validation_mode"] = ValidationMode(value)
            elif isinstance(value, ValidationMode):
                kwargs["validation_mode"] = value
            else:
                raise ValueError(
                    "validation_mode must be a string or ValidationMode enum value"
                )

        if "validation_method" in data:
            value = data["validation_method"]
            if isinstance(value, str):
                kwargs["validation_method"] = ValidationMethod(value)
            elif isinstance(value, ValidationMethod):
                kwargs["validation_method"] = value
            else:
                raise ValueError(
                    "validation_method must be a string or ValidationMethod enum value"
                )

        if "allow_self_signed" in data:
            kwargs["allow_self_signed"] = data["allow_self_signed"]

        if "check_revocation" in data:
            kwargs["check_revocation"] = data["check_revocation"]

        if "check_timestamp" in data:
            kwargs["check_timestamp"] = data["check_timestamp"]

        if "use_system_trust" in data:
            kwargs["use_system_trust"] = data["use_system_trust"]

        if "network_timeout" in data:
            kwargs["network_timeout"] = data["network_timeout"]

        return cls(**kwargs)

    def __repr__(self) -> str:
        return (
            f"ValidationOptions("
            f"validation_mode={self.validation_mode!r}, "
            f"validation_method={self.validation_method!r})"
        )


@dataclass
class ValidationResult:
    """Structured result returned by signature validation.

    Attributes
    ----------
    status:
        The overall outcome (:class:`ValidationStatus`).
    message:
        Human-readable summary of the validation outcome.
    errors:
        A list of individual error / warning strings.  Empty when the
        signature is valid.
    signer:
        Human-readable signer identity (certificate subject), when available.
    trust_status:
        Result of certificate-chain trust evaluation (:class:`TrustStatus`).
    revocation_status:
        Result of revocation checking (:class:`RevocationStatus`).
    timestamp:
        Verified RFC 3161 timestamp information, or ``None`` when absent.
    certification_level:
        DocMDP certification level (:class:`CertificationLevel`) when the
        signature is a certifying signature.
    signed_at:
        Claimed signing time (from the CMS ``signing-time`` attribute), if any.
        It is descriptive and is never used as proof of historical validity.
    trusted_at:
        Time established by a fully validated RFC 3161 timestamp, if any.
    validated_at:
        Time used to check certificate validity: trusted timestamp time when
        available, otherwise the current UTC time.
    pades_level:
        PAdES baseline level (:class:`PadesLevel`) the signature satisfies, or
        :attr:`PadesLevel.NONE` for a bare PKCS#7 signature.
    """

    status: ValidationStatus
    message: str = ""
    errors: list[str] = field(default_factory=list)
    signer: str | None = None
    trust_status: TrustStatus | None = None
    revocation_status: RevocationStatus | None = None
    timestamp: Any | None = None
    certification_level: CertificationLevel | None = None
    signed_at: str | None = None
    pades_level: PadesLevel | None = None
    trusted_at: str | None = None
    validated_at: str | None = None

    @property
    def is_valid(self) -> bool:
        """Return ``True`` when the signature passed all checks."""
        return self.status == ValidationStatus.VALID

    @property
    def is_pades_baseline(self) -> bool:
        """Return ``True`` if ``pades_level`` is a PAdES baseline level (B, T, LT, LTA)."""
        if self.pades_level is None:
            return False
        # Accept both PadesLevel enum members and string values
        if isinstance(self.pades_level, PadesLevel):
            return self.pades_level in (PadesLevel.B, PadesLevel.T, PadesLevel.LT, PadesLevel.LTA)
        # Also handle string values for backwards compatibility
        return self.pades_level in ("B", "T", "LT", "LTA")

    def __repr__(self) -> str:
        return (
            f"ValidationResult("
            f"status={self.status!r}, "
            f"message={self.message!r}, "
            f"errors={self.errors!r})"
        )
