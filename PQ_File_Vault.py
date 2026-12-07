

import hashlib
import os
import secrets
from typing import List, Tuple

from pq_vault.core.PQ_File_Vault_Lattice_KEM import LatticeKEM
from pq_vault.core.PQ_File_Vault_Padding import pack_envelope, unpack_envelope
from pq_vault.core.PQ_File_Vault_Symmetric import SymmetricAE
from pq_vault.format.PQ_File_Vault_Container import (
    VaultHeader,
    RecipientSlot,
    FORMAT_VERSION_1,
    CIPHER_SUITE_KYBER512_SHAKE256,
)


class VaultManager:
    """Core interface for archiving, retrieving, and managing post-quantum files."""

    @staticmethod
    def get_fingerprint(pk_bytes: bytes) -> bytes:
        """Computes a 16-byte key identifier from a public key."""
        return hashlib.sha3_256(pk_bytes).digest()[:16]

    @staticmethod
    def encrypt_vault(
        source_filename: str,
        payload_data: bytes,
        recipient_pks: List[bytes]
    ) -> bytes:
        """
        Encrypts a file under one or multiple recipient public keys.
        """
        if not recipient_pks:
            raise ValueError("Must provide at least one recipient public key")

        # 1. Generate master File Encryption Key (FEK)
        fek = secrets.token_bytes(32)
        salt = secrets.token_bytes(16)
        nonce = secrets.token_bytes(16)

        # 2. Wrap FEK for each recipient using Lattice-KEM
        recipient_slots: List[RecipientSlot] = []
        for pk in recipient_pks:
            fp = VaultManager.get_fingerprint(pk)
            kem_ct, shared_secret = LatticeKEM.encaps(pk)
            # Mask the FEK using the KEM shared secret
            wrapped_fek = SymmetricAE.encrypt(shared_secret, nonce, fek)
            recipient_slots.append(RecipientSlot(fp, kem_ct, wrapped_fek))

        # 3. Pack payload with metadata hiding into bucket
        padded_envelope = pack_envelope(source_filename, payload_data)

        # 4. Stream-encrypt payload with FEK
        k_enc, k_mac = SymmetricAE.derive_keys(fek, salt)
        ciphertext = SymmetricAE.encrypt(k_enc, nonce, padded_envelope)

        # 5. Build Container & Compute HMAC over (Header || Ciphertext)
        header = VaultHeader(
            version=FORMAT_VERSION_1,
            cipher_suite=CIPHER_SUITE_KYBER512_SHAKE256,
            salt=salt,
            nonce=nonce,
            recipients=recipient_slots,
            payload_length=len(ciphertext)
        )
        header_bytes = header.serialize()
        authenticated_data = header_bytes + ciphertext
        mac_tag = SymmetricAE.compute_mac(k_mac, authenticated_data)

        return authenticated_data + mac_tag

    @staticmethod
    def decrypt_vault(vault_bytes: bytes, recipient_sk: bytes) -> Tuple[str, bytes]:
        """
        Decrypts vault using a recipient's secret key.
        Returns: (original_filename, raw_payload)
        """
        if len(vault_bytes) < 32:
            raise ValueError("Vault container corrupted: file too small")

        # 1. Parse Header
        header, header_size = VaultHeader.deserialize(vault_bytes)
        payload_end = header_size + header.payload_length
        if payload_end + 32 != len(vault_bytes):
            raise ValueError("Container size mismatch: payload damaged or modified")

        ciphertext = vault_bytes[header_size:payload_end]
        received_mac = vault_bytes[payload_end:]

        # 2. Find matching recipient slot
        # sk format: s0(384) + s1(384) + pk(800)
        recipient_pk = recipient_sk[768:]
        my_fp = VaultManager.get_fingerprint(recipient_pk)

        matched_slot = None
        for slot in header.recipients:
            if secrets.compare_digest(slot.fingerprint, my_fp):
                matched_slot = slot
                break

        if matched_slot is None:
            raise PermissionError("Access Denied: Recipient private key does not match any vault slot")

        # 3. Decapsulate KEM shared secret & unwrap FEK
        shared_secret = LatticeKEM.decaps(recipient_sk, matched_slot.kem_ciphertext)
        fek = SymmetricAE.decrypt(shared_secret, header.nonce, matched_slot.wrapped_fek)

        # 4. Verify HMAC before touching payload (Strict Encrypt-then-MAC)
        k_enc, k_mac = SymmetricAE.derive_keys(fek, header.salt)
        header_and_payload = vault_bytes[:payload_end]
        if not SymmetricAE.verify_mac(k_mac, header_and_payload, received_mac):
            raise ValueError("Integrity check failed: Tampered container or invalid key")

        # 5. Decrypt and Unpack Envelope
        padded_envelope = SymmetricAE.decrypt(k_enc, header.nonce, ciphertext)
        return unpack_envelope(padded_envelope)

    @staticmethod
    def rotate_keys(
        vault_bytes: bytes,
        authorized_sk: bytes,
        new_recipient_pks: List[bytes]
    ) -> bytes:
        """
        Rotates recipient keys without decrypting or re-encrypting the payload data.
        Verifies container integrity, decapsulates the FEK, re-wraps the FEK for the
        new set of public keys, and recomputes the HMAC tag over the existing payload.
        """
        header, header_size = VaultHeader.deserialize(vault_bytes)
        payload_end = header_size + header.payload_length
        ciphertext = vault_bytes[header_size:payload_end]
        received_mac = vault_bytes[payload_end:]

        # Recover FEK using authorized key
        authorized_pk = authorized_sk[768:]
        my_fp = VaultManager.get_fingerprint(authorized_pk)

        matched_slot = None
        for slot in header.recipients:
            if secrets.compare_digest(slot.fingerprint, my_fp):
                matched_slot = slot
                break

        if matched_slot is None:
            raise PermissionError("Rotation Denied: Private key is not authorized on this vault")

        shared_secret = LatticeKEM.decaps(authorized_sk, matched_slot.kem_ciphertext)
        fek = SymmetricAE.decrypt(shared_secret, header.nonce, matched_slot.wrapped_fek)

        # Verify integrity
        _, k_mac = SymmetricAE.derive_keys(fek, header.salt)
        if not SymmetricAE.verify_mac(k_mac, vault_bytes[:payload_end], received_mac):
            raise ValueError("Integrity check failed: Cannot rotate keys on a tampered container")

        # Build new recipient slots
        new_slots: List[RecipientSlot] = []
        for pk in new_recipient_pks:
            fp = VaultManager.get_fingerprint(pk)
            kem_ct, ss = LatticeKEM.encaps(pk)
            w_fek = SymmetricAE.encrypt(ss, header.nonce, fek)
            new_slots.append(RecipientSlot(fp, kem_ct, w_fek))

        # Re-serialize new header with existing salt, nonce, and ciphertext
        new_header = VaultHeader(
            version=header.version,
            cipher_suite=header.cipher_suite,
            salt=header.salt,
            nonce=header.nonce,
            recipients=new_slots,
            payload_length=len(ciphertext)
        )
        new_header_bytes = new_header.serialize()
        new_auth_data = new_header_bytes + ciphertext
        new_mac = SymmetricAE.compute_mac(k_mac, new_auth_data)

        return new_auth_data + new_mac