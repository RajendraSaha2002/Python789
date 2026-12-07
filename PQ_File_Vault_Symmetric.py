

import hashlib
import hmac
import secrets


class SymmetricAE:
    """Encrypt-then-MAC (EtM) authenticated stream cipher using SHA-3 primitives."""

    @staticmethod
    def derive_keys(fek: bytes, salt: bytes) -> tuple[bytes, bytes]:
        """
        Derives dedicated encryption and MAC keys from File Encryption Key (FEK).
        """
        k_enc = hashlib.shake_256(fek + salt + b"ENCRYPTION").digest(32)
        k_mac = hashlib.shake_256(fek + salt + b"AUTHENTICATION").digest(32)
        return k_enc, k_mac

    @staticmethod
    def encrypt(k_enc: bytes, nonce: bytes, plaintext: bytes) -> bytes:
        """
        Encrypts plaintext using SHAKE-256 keystream XOR.
        """
        length = len(plaintext)
        if length == 0:
            return b""
        keystream = hashlib.shake_256(k_enc + nonce).digest(length)
        return bytes(p ^ k for p, k in zip(plaintext, keystream))

    @staticmethod
    def decrypt(k_enc: bytes, nonce: bytes, ciphertext: bytes) -> bytes:
        """
        Decrypts ciphertext using SHAKE-256 keystream XOR (symmetric operation).
        """
        return SymmetricAE.encrypt(k_enc, nonce, ciphertext)

    @staticmethod
    def compute_mac(k_mac: bytes, authenticated_data: bytes) -> bytes:
        """
        Computes 256-bit HMAC-SHA3 authentication tag over the entire authenticated header and payload.
        """
        return hmac.new(k_mac, authenticated_data, hashlib.sha3_256).digest()

    @staticmethod
    def verify_mac(k_mac: bytes, authenticated_data: bytes, expected_mac: bytes) -> bool:
        """
        Constant-time MAC comparison.
        """
        computed = SymmetricAE.compute_mac(k_mac, authenticated_data)
        return secrets.compare_digest(computed, expected_mac)