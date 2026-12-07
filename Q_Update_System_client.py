

import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any
from quantum_update.crypto.Q_Update_System_merkle import MerkleTreeMSS
from quantum_update.tuf.Q_Update_System_metadata import hash_canonical, canonical_json


class VerificationError(Exception):
    """Raised when metadata or package payload verification fails."""


class FreezeAttackError(VerificationError):
    """Raised when an attacker provides expired metadata."""


class RollbackAttackError(VerificationError):
    """Raised when an attacker provides an older metadata version."""


class TUFVerifierClient:
    """Client verification engine with rollback and freeze protections."""

    def __init__(self, client_storage: Path, trusted_root_json: Path):
        self.storage = client_storage
        self.storage.mkdir(parents=True, exist_ok=True)

        # Load trusted root bootstrap
        self.trusted_root = json.loads(trusted_root_json.read_bytes())
        self.cached_targets_version = 0
        self.cached_timestamp_version = 0

    def _verify_xmss_signature(self, role_key_id: str, digest: bytes, signature_dict: Dict[str, Any]) -> bool:
        """Verifies signature against the public key declared in trusted root."""
        key_info = self.trusted_root["signed"]["keys"][role_key_id]
        root_pk = bytes.fromhex(key_info["keyval"])
        height = key_info["height"]
        return MerkleTreeMSS.verify(root_pk, digest, signature_dict, height)

    def verify_and_install(
        self,
        package_name: str,
        repo_metadata_dir: Path,
        repo_targets_dir: Path,
        install_dest_dir: Path,
    ) -> Path:
        """
        Executes complete verification flow:
        1. Validates timestamp.json (Freshness, Anti-freeze, Anti-rollback)
        2. Validates targets.json (Integrity, Manifest matches timestamp)
        3. Validates package binary against hashes and lengths
        """
        now = datetime.now(timezone.utc)

        # ---------------------------------------------------------------------
        # Step 1: Verify Timestamp Metadata
        # ---------------------------------------------------------------------
        ts_file = json.loads((repo_metadata_dir / "timestamp.json").read_bytes())
        ts_signed = ts_file["signed"]
        ts_digest = hash_canonical(ts_signed)

        if not self._verify_xmss_signature("timestamp_key", ts_digest, ts_file["signatures"][0]):
            raise VerificationError("Timestamp metadata signature invalid!")

        ts_expiry = datetime.fromisoformat(ts_signed["expires"])
        if now > ts_expiry:
            raise FreezeAttackError(f"Freeze Attack Detected! Timestamp expired on {ts_expiry} (Current: {now})")

        if ts_signed["version"] < self.cached_timestamp_version:
            raise RollbackAttackError(
                f"Rollback Attack Detected! Timestamp version {ts_signed['version']} < {self.cached_timestamp_version}"
            )

        # ---------------------------------------------------------------------
        # Step 2: Verify Targets Metadata
        # ---------------------------------------------------------------------
        targets_file = json.loads((repo_metadata_dir / "targets.json").read_bytes())
        targets_signed = targets_file["signed"]
        targets_digest = hash_canonical(targets_signed)

        if not self._verify_xmss_signature("targets_key", targets_digest, targets_file["signatures"][0]):
            raise VerificationError("Targets metadata signature invalid!")

        # Verify Targets matches what Timestamp committed to
        expected_targets_hash = ts_signed["snapshot"]["targets_hash"]
        if targets_digest.hex() != expected_targets_hash:
            raise VerificationError("Targets metadata does not match hash committed in timestamp.json!")

        targets_expiry = datetime.fromisoformat(targets_signed["expires"])
        if now > targets_expiry:
            raise FreezeAttackError(f"Freeze Attack Detected! Targets expired on {targets_expiry}")

        if targets_signed["version"] < self.cached_targets_version:
            raise RollbackAttackError(
                f"Rollback Attack Detected! Targets version {targets_signed['version']} < {self.cached_targets_version}"
            )

        # ---------------------------------------------------------------------
        # Step 3: Verify and Extract Package Binary
        # ---------------------------------------------------------------------
        manifest = targets_signed["targets"]
        if package_name not in manifest:
            raise VerificationError(f"Package '{package_name}' not listed in signed targets manifest.")

        pkg_info = manifest[package_name]
        pkg_file = repo_targets_dir / package_name
        if not pkg_file.exists():
            raise FileNotFoundError(f"Package binary '{package_name}' not found in repository.")

        raw_binary = pkg_file.read_bytes()

        # Check payload length
        if len(raw_binary) != pkg_info["length"]:
            raise VerificationError(f"Length mismatch for {package_name}: {len(raw_binary)} != {pkg_info['length']}")

        # Check cryptographically binding hashes
        calc_sha256 = hashlib.sha256(raw_binary).hexdigest()
        calc_sha3 = hashlib.sha3_256(raw_binary).hexdigest()

        if calc_sha256 != pkg_info["hashes"]["sha256"] or calc_sha3 != pkg_info["hashes"]["sha3_256"]:
            raise VerificationError(f"Hash validation failed for '{package_name}'! Potential supply chain tampering.")

        # Update cache state upon complete validation
        self.cached_timestamp_version = ts_signed["version"]
        self.cached_targets_version = targets_signed["version"]

        install_dest_dir.mkdir(parents=True, exist_ok=True)
        final_dest = install_dest_dir / package_name
        final_dest.write_bytes(raw_binary)
        return final_dest