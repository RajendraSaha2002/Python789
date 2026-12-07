

import hashlib
import secrets
from typing import List, Tuple


class LamportOTS:
    """
    Lamport One-Time Signature Scheme for 256-bit digests.
    Private key: 256 pairs of 32-byte random values (16,384 bytes).
    Public key:  256 pairs of SHA-256 hashes (16,384 bytes).
    """

    DIGEST_BITS = 256

    @staticmethod
    def keygen() -> Tuple[List[Tuple[bytes, bytes]], List[Tuple[bytes, bytes]]]:
        """Generates a private and public key pair."""
        priv_key: List[Tuple[bytes, bytes]] = []
        pub_key: List[Tuple[bytes, bytes]] = []

        for _ in range(LamportOTS.DIGEST_BITS):
            sk0 = secrets.token_bytes(32)
            sk1 = secrets.token_bytes(32)
            pk0 = hashlib.sha256(sk0).digest()
            pk1 = hashlib.sha256(sk1).digest()
            priv_key.append((sk0, sk1))
            pub_key.append((pk0, pk1))

        return priv_key, pub_key

    @staticmethod
    def sign(priv_key: List[Tuple[bytes, bytes]], message_digest: bytes) -> List[bytes]:
        """Signs a 32-byte message digest."""
        if len(message_digest) != 32:
            raise ValueError("Message digest must be exactly 32 bytes.")

        sig: List[bytes] = []
        for byte_idx, byte_val in enumerate(message_digest):
            for bit_idx in range(8):
                bit = (byte_val >> (7 - bit_idx)) & 1
                pair_idx = byte_idx * 8 + bit_idx
                sig.append(priv_key[pair_idx][bit])

        return sig

    @staticmethod
    def verify(pub_key: List[Tuple[bytes, bytes]], message_digest: bytes, signature: List[bytes]) -> bool:
        """Verifies a Lamport signature against a 32-byte digest."""
        if len(message_digest) != 32 or len(signature) != LamportOTS.DIGEST_BITS:
            return False

        for byte_idx, byte_val in enumerate(message_digest):
            for bit_idx in range(8):
                bit = (byte_val >> (7 - bit_idx)) & 1
                pair_idx = byte_idx * 8 + bit_idx
                revealed_sk = signature[pair_idx]
                expected_pk = pub_key[pair_idx][bit]
                if hashlib.sha256(revealed_sk).digest() != expected_pk:
                    return False

        return True