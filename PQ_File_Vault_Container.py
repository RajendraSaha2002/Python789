

import struct
from dataclasses import dataclass
from typing import List, Tuple

MAGIC = b"PQFB"
FORMAT_VERSION_1 = 1
CIPHER_SUITE_KYBER512_SHAKE256 = 1


@dataclass
class RecipientSlot:
    fingerprint: bytes  # 16 bytes truncated SHA3-256 of recipient PK
    kem_ciphertext: bytes  # 1152 bytes Lattice KEM ciphertext
    wrapped_fek: bytes  # 32 bytes FEK encrypted with KEM shared secret


@dataclass
class VaultHeader:
    version: int
    cipher_suite: int
    salt: bytes
    nonce: bytes
    recipients: List[RecipientSlot]
    payload_length: int

    def serialize(self) -> bytes:
        """Serializes header into raw bytes for authenticated storage."""
        buf = bytearray()
        buf.extend(MAGIC)
        buf.extend(struct.pack(">HH", self.version, self.cipher_suite))
        buf.extend(self.salt)
        buf.extend(self.nonce)
        buf.extend(struct.pack(">H", len(self.recipients)))

        for r in self.recipients:
            buf.extend(r.fingerprint)
            buf.extend(r.kem_ciphertext)
            buf.extend(r.wrapped_fek)

        buf.extend(struct.pack(">Q", self.payload_length))
        return bytes(buf)

    @classmethod
    def deserialize(cls, data: bytes) -> Tuple["VaultHeader", int]:
        """Parses header and returns (VaultHeader, header_byte_size)."""
        if len(data) < 42:
            raise ValueError("Data too small to contain valid vault header")

        if data[0:4] != MAGIC:
            raise ValueError("Invalid magic bytes: not a PQ-Vault container")

        version, suite = struct.unpack(">HH", data[4:8])
        if version != FORMAT_VERSION_1:
            raise ValueError(f"Unsupported format version: {version}")

        salt = data[8:24]
        nonce = data[24:40]
        num_recipients = struct.unpack(">H", data[40:42])[0]

        offset = 42
        recipients = []
        for _ in range(num_recipients):
            fp = data[offset:offset + 16]
            offset += 16
            kem_ct = data[offset:offset + 1152]
            offset += 1152
            w_fek = data[offset:offset + 32]
            offset += 32
            recipients.append(RecipientSlot(fp, kem_ct, w_fek))

        payload_length = struct.unpack(">Q", data[offset:offset + 8])[0]
        offset += 8

        return cls(version, suite, salt, nonce, recipients, payload_length), offset