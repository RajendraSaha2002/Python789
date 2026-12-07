__version__ = "1.0.0"
__all__ = ["test_lattice_kem_roundtrip", "test_multi_recipient_encryption"]

import os
from pq_vault.core.PQ_File_Vault_Lattice_KEM import LatticeKEM
from pq_vault.PQ_File_Vault import VaultManager


def test_lattice_kem_roundtrip():
    print("[*] Test 1: Lattice KEM Keygen -> Encap -> Decap roundtrip...")
    pk, sk = LatticeKEM.keygen()
    ct, ss_enc = LatticeKEM.encaps(pk)
    ss_dec = LatticeKEM.decaps(sk, ct)
    assert ss_enc == ss_dec, "Lattice KEM failed: shared secrets do not match"
    print("    [+] Passed: Symmetric shared keys match perfectly.")


def test_multi_recipient_encryption():
    print("\n[*] Test 2: Multi-Recipient Archival Simulation (Medical Records)...")
    # Generate 3 distinct recipient keypairs (e.g. Dr. Alice, Dr. Bob, Compliance Officer Charlie)
    alice_pk, alice_sk = LatticeKEM.keygen()
    bob_pk, bob_sk = LatticeKEM.keygen()
    charlie_pk, charlie_sk = LatticeKEM.keygen()

    confidential_data = b"PATIENT_ID: 9812401; DIAGNOSIS: GENOMIC_ANOMALY; CLASSIFIED: LEVEL_4;" * 50
    original_filename = "patient_genomics_record_2026.dat"

    # Encrypt for Alice and Bob only
    vault_bytes = VaultManager.encrypt_vault(
        original_filename,
        confidential_data,
        [alice_pk, bob_pk]
    )

    # Verify Alice can decrypt
    name_a, data_a = VaultManager.decrypt_vault(vault_bytes, alice_sk)
    assert name_a == original_filename and data_a == confidential_data
    print("    [+] Alice successfully decrypted the archive.")

    # Verify Bob can decrypt
    name_b, data_b = VaultManager.decrypt_vault(vault_bytes, bob_sk)
    assert name_b == original_filename and data_b == confidential_data
    print("    [+] Bob successfully decrypted the archive.")

    # Verify Charlie (not in recipients) is blocked
    try:
        VaultManager.decrypt_vault(vault_bytes, charlie_sk)
        assert False, "Charlie was able to decrypt without authorization"
    except PermissionError:
        print("    [+] Charlie was correctly denied access (no matching slot).")

    return vault_bytes, alice_sk, bob_pk, charlie_pk, charlie_sk, confidential_data


def test_metadata_hiding_and_bucketing():
    print("\n[*] Test 3: Metadata Hiding & Traffic Analysis Resistance...")
    small_data = b"Top secret brief"
    pk, sk = LatticeKEM.keygen()
    vault = VaultManager.encrypt_vault("secret.txt", small_data, [pk])

    # The payload must be padded to at least the 4KB or 64KB bucket, hiding true size
    assert len(vault) >= 4096, "Padding failed: Vault size is leaking payload length"
    print(f"    [+] Passed: 16-byte message expanded into discrete {len(vault):,} byte bucket.")


def test_key_rotation_without_payload_reencryption(vault_bytes, alice_sk, charlie_pk, charlie_sk, expected_data):
    print("\n[*] Test 4: Key Rotation (Revoke Bob, Enroll Charlie) without Re-encrypting Data...")

    # Alice (authorized admin) rotates keys: replaces (Alice, Bob) with (Charlie)
    rotated_vault = VaultManager.rotate_keys(vault_bytes, alice_sk, [charlie_pk])

    # Verify Charlie can now decrypt
    name_c, data_c = VaultManager.decrypt_vault(rotated_vault, charlie_sk)
    assert data_c == expected_data
    print("    [+] Charlie can now decrypt the existing archive.")

    # Verify Alice is now revoked and cannot decrypt
    try:
        VaultManager.decrypt_vault(rotated_vault, alice_sk)
        assert False, "Revoked key was still able to decrypt"
    except PermissionError:
        print("    [+] Alice was successfully revoked.")


def test_tamper_resistance(vault_bytes, alice_sk):
    print("\n[*] Test 5: Malicious Tamper Detection (Adversary Bit-Flip Attack)...")
    tampered = bytearray(vault_bytes)
    # Flip bit in ciphertext body
    tampered[-50] ^= 0x01

    try:
        VaultManager.decrypt_vault(bytes(tampered), alice_sk)
        assert False, "Tampered ciphertext bypassed HMAC verification!"
    except ValueError as e:
        print(f"    [+] Passed: HMAC verification blocked tampered file: {e}")


def main():
    print("===============================================================")
    print("  POST-QUANTUM FILE VAULT: FULL SYSTEM VERIFICATION SUITE       ")
    print("===============================================================")
    test_lattice_kem_roundtrip()
    vault_bytes, alice_sk, bob_pk, charlie_pk, charlie_sk, expected_data = test_multi_recipient_encryption()
    test_metadata_hiding_and_bucketing()
    test_key_rotation_without_payload_reencryption(vault_bytes, alice_sk, charlie_pk, charlie_sk, expected_data)
    test_tamper_resistance(vault_bytes, alice_sk)
    print("\n[+] ALL TESTS COMPLETED SUCCESSFULLY!")


if __name__ == "__main__":
    main()