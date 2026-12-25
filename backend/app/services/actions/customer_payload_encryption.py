"""Typed encrypted payload envelope shared by customer Action factories."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class EncryptedCustomerPayload:
    """Ciphertext plus the exact immutable key reference and version used."""

    ciphertext: bytes = field(repr=False)
    key_ref: str
    key_version: int

    def __post_init__(self) -> None:
        if not isinstance(self.ciphertext, bytes) or not self.ciphertext:
            raise ValueError("encrypted customer payload ciphertext is invalid")
        if (
            not isinstance(self.key_ref, str)
            or not self.key_ref.strip()
            or len(self.key_ref) > 512
        ):
            raise ValueError("encrypted customer payload key reference is invalid")
        if isinstance(self.key_version, bool) or self.key_version < 1:
            raise ValueError("encrypted customer payload key version must be positive")
