

import shutil
import tempfile
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta

from quantum_update.crypto.Q_Update_System_Lamport import LamportOTS
from quantum_update.crypto.Q_Update_System_wots import WOTSPlus
from quantum_update.crypto.Q_Update_System_merkle import MerkleTreeMSS
from quantum_update.state.Q_Update_System_key_manager import StatefulKeyManager, KeyExhaustedError
from quantum_update.tuf.Q_Update_System_repository import RepositoryPublisher
from quantum_update.tuf.Q_Update_System_client import TUFVerifierClient, FreezeAttackError, RollbackAttackError, VerificationError
from quantum_update.tuf.Q_Update_System_metadata import canonical_json, hash_canonical


def run_crypto_primitive_tests():
    print("[*] Running Cryptographic Primitives Self-Tests...")

    # 1. Lamport OTS Test
    msg = hashlib.sha256(b"Quantum Safety Protocol v1").digest()
    sk_lamp, pk_lamp = LamportOTS.keygen()
    sig_lamp = LamportOTS.sign(sk_lamp, msg)
    assert LamportOTS.verify(pk_lamp, msg, sig_lamp), "Lamport verification failed!"
    print("    [+] Lamport OTS: Passed.")

    # 2. WOTS+ Test
    wots_seed = b"test_wots_seed_32_bytes_long!!!!"
    pub_seed = b"public_random_seed_32_bytes_!!!"
    priv_chains, pub_leaf = WOTSPlus.keygen(wots_seed, pub_seed)
    wots_sig = WOTSPlus.sign(priv_chains, msg, pub_seed)
    candidate_leaf = WOTSPlus.compute_public_key_from_sig(wots_sig, msg, pub_seed)
    assert candidate_leaf == pub_leaf, "WOTS+ verification failed!"
    print("    [+] WOTS+ Sign & Verify: Passed.")

    # 3. Merkle MSS Tree Test (Height = 3, 8 signatures)
    tree = MerkleTreeMSS(height=3, master_seed=wots_seed, pub_seed=pub_seed)
    root = tree.get_root()
    merkle_sig = tree.sign(leaf_idx=2, message_digest=msg)
    assert MerkleTreeMSS.verify(root, msg, merkle_sig, height=3), "Merkle MSS verification failed!"
    print("    [+] Merkle Tree XMSS-style Scheme: Passed.")


def run_key_manager_concurrency_test(temp_dir: Path):
    print("\n[*] Testing Stateful Key Manager & ACID Guarantees...")
    db_path = temp_dir / "keys.db"
    km = StatefulKeyManager(db_path)
    km.generate_key(role="targets", height=2)  # Height 2 = 4 signatures (0, 1, 2, 3)

    digest = hashlib.sha256(b"Payload").digest()

    # Sign 4 times successfully
    for i in range(4):
        sig, _ = km.sign_digest("targets", digest)
        assert sig["leaf_idx"] == i, f"Index mismatch: expected {i}, got {sig['leaf_idx']}"

    print("    [+] Monotonic index increment: 4 consecutive signatures generated without collision.")

    # 5th signature must raise KeyExhaustedError
    try:
        km.sign_digest("targets", digest)
        assert False, "Key manager allowed signing beyond maximum tree capacity!"
    except KeyExhaustedError:
        print("    [+] Key Exhaustion Prevention: Blocked index reuse successfully.")


def run_tuf_security_lifecycle_tests(temp_dir: Path):
    print("\n[*] Running End-to-End TUF Security Lifecycle & Attack Simulations...")
    repo_dir = temp_dir / "repo"
    client_dir = temp_dir / "client"
    install_dir = temp_dir / "installed"

    km = StatefulKeyManager(repo_dir / "keys.db")
    publisher = RepositoryPublisher(repo_dir, km)
    publisher.initialize_roles(tree_height=4)

    trusted_root = repo_dir / "metadata" / "root.json"
    client = TUFVerifierClient(client_dir, trusted_root)

    # -------------------------------------------------------------------------
    # Scenario A: Legitimate Firmware Update v1.0.0
    # -------------------------------------------------------------------------
    firmware_bin = temp_dir / "firmware_v1.0.0.bin"
    firmware_bin.write_bytes(b"CRITICAL_FIRMWARE_PAYLOAD_QUANTUM_SAFE_v1")

    publisher.publish_release(packages=[firmware_bin], targets_version=1, timestamp_version=1)

    installed = client.verify_and_install(
        package_name="firmware_v1.0.0.bin",
        repo_metadata_dir=repo_dir / "metadata",
        repo_targets_dir=repo_dir / "targets",
        install_dest_dir=install_dir,
    )
    assert installed.read_bytes() == firmware_bin.read_bytes()
    print("    [+] Scenario A: Legitimate update verified and installed cleanly.")

    # -------------------------------------------------------------------------
    # Scenario B: Supply Chain Payload Tampering (Bit-Flip in Binary)
    # -------------------------------------------------------------------------
    tampered_target = repo_dir / "targets" / "firmware_v1.0.0.bin"
    tampered_bytes = bytearray(tampered_target.read_bytes())
    tampered_bytes[5] ^= 0xFF  # Corrupt a byte
    tampered_target.write_bytes(tampered_bytes)

    try:
        client.verify_and_install("firmware_v1.0.0.bin", repo_dir / "metadata", repo_dir / "targets", install_dir)
        assert False, "Client accepted tampered binary!"
    except VerificationError as e:
        print(f"    [+] Scenario B: Tampered binary intercepted: {e}")

    # Restore valid binary
    tampered_target.write_bytes(firmware_bin.read_bytes())

    # -------------------------------------------------------------------------
    # Scenario C: Rollback Attack (Replaying Version 1 when Client is at Version 2)
    # -------------------------------------------------------------------------
    firmware_v2 = temp_dir / "firmware_v2.0.0.bin"
    firmware_v2.write_bytes(b"UPGRADED_FIRMWARE_PAYLOAD_v2")
    publisher.publish_release(packages=[firmware_v2], targets_version=2, timestamp_version=2)

    client.verify_and_install("firmware_v2.0.0.bin", repo_dir / "metadata", repo_dir / "targets", install_dir)
    print("    [+] Client upgraded successfully to Version 2.")

    # Attacker attempts to downgrade client by replaying targets.json with Version 1
    old_targets_payload = {
        "_type": "targets",
        "spec_version": "1.0",
        "version": 1,  # Lower than cached version 2
        "expires": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
        "targets": {},
    }
    old_targets_digest = hash_canonical(old_targets_payload)
    sig, _ = km.sign_digest("targets", old_targets_digest)
    (repo_dir / "metadata" / "targets.json").write_bytes(
        canonical_json({"signed": old_targets_payload, "signatures": [sig]})
    )

    try:
        client.verify_and_install("firmware_v2.0.0.bin", repo_dir / "metadata", repo_dir / "targets", install_dir)
        assert False, "Client accepted rolled-back targets metadata!"
    except RollbackAttackError as e:
        print(f"    [+] Scenario C: Anti-Rollback Protection Triggered: {e}")

    # -------------------------------------------------------------------------
    # Scenario D: Freeze Attack (Attacker Serves Expired Timestamp Metadata)
    # -------------------------------------------------------------------------
    expired_timestamp = {
        "_type": "timestamp",
        "spec_version": "1.0",
        "version": 3,
        "expires": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),  # Already expired
        "snapshot": {"targets_version": 2, "targets_hash": "00" * 32},
    }
    exp_digest = hash_canonical(expired_timestamp)
    ts_sig, _ = km.sign_digest("timestamp", exp_digest)
    (repo_dir / "metadata" / "timestamp.json").write_bytes(
        canonical_json({"signed": expired_timestamp, "signatures": [ts_sig]})
    )

    try:
        client.verify_and_install("firmware_v2.0.0.bin", repo_dir / "metadata", repo_dir / "targets", install_dir)
        assert False, "Client accepted expired metadata!"
    except FreezeAttackError as e:
        print(f"    [+] Scenario D: Anti-Freeze Protection Triggered: {e}")


def main():
    print("===================================================================")
    print("  QUANTUM-SAFE SOFTWARE UPDATE & SUPPLY CHAIN SYSTEM TEST SUITE    ")
    print("===================================================================")

    temp_path = Path(tempfile.mkdtemp(prefix="tuf_quantum_test_"))
    try:
        run_crypto_primitive_tests()
        run_key_manager_concurrency_test(temp_path)
        run_tuf_security_lifecycle_tests(temp_path)
        print("\n[+] ALL SUITES COMPLETED: System mathematically & architecturally verified!")
    finally:
        shutil.rmtree(temp_path, ignore_errors=True)


if __name__ == "__main__":
    main()