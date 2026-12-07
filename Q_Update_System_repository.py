

import hashlib
import json
from pathlib import Path
from typing import Dict, Any, List
from quantum_update.state.Q_Update_System_key_manager import StatefulKeyManager
from quantum_update.tuf.Q_Update_System_metadata import (
    canonical_json,
    hash_canonical,
    create_root_metadata,
    create_targets_metadata,
    create_timestamp_metadata,
)


class RepositoryPublisher:
    """Manages update releases, hashes packages, and signs metadata roles."""

    def __init__(self, repo_dir: Path, key_manager: StatefulKeyManager):
        self.repo_dir = repo_dir
        self.metadata_dir = repo_dir / "metadata"
        self.targets_dir = repo_dir / "targets"
        self.km = key_manager

        self.metadata_dir.mkdir(parents=True, exist_ok=True)
        self.targets_dir.mkdir(parents=True, exist_ok=True)

    def initialize_roles(self, tree_height: int = 4) -> None:
        """Initializes stateful keys for Root, Targets, and Timestamp roles and writes root.json."""
        root_pk = self.km.generate_key("root", tree_height)
        targets_pk = self.km.generate_key("targets", tree_height)
        timestamp_pk = self.km.generate_key("timestamp", tree_height)

        keys_schema = {
            "root_key": {"type": "xmss", "height": tree_height, "keyval": root_pk.hex()},
            "targets_key": {"type": "xmss", "height": tree_height, "keyval": targets_pk.hex()},
            "timestamp_key": {"type": "xmss", "height": tree_height, "keyval": timestamp_pk.hex()},
        }
        roles_schema = {
            "root": {"key_ids": ["root_key"], "threshold": 1},
            "targets": {"key_ids": ["targets_key"], "threshold": 1},
            "timestamp": {"key_ids": ["timestamp_key"], "threshold": 1},
        }

        root_payload = create_root_metadata(version=1, keys=keys_schema, roles=roles_schema)
        root_digest = hash_canonical(root_payload)
        sig, _ = self.km.sign_digest("root", root_digest)

        root_file = {"signed": root_payload, "signatures": [sig]}
        (self.metadata_dir / "root.json").write_bytes(canonical_json(root_file))

    def publish_release(self, packages: List[Path], targets_version: int, timestamp_version: int) -> None:
        """Hashes package binaries, stages them, and produces signed targets and timestamp metadata."""
        targets_dict: Dict[str, Any] = {}

        for pkg in packages:
            data = pkg.read_bytes()
            sha256_hash = hashlib.sha256(data).hexdigest()
            sha3_hash = hashlib.sha3_256(data).hexdigest()

            # Copy to targets repository
            dest = self.targets_dir / pkg.name
            dest.write_bytes(data)

            targets_dict[pkg.name] = {
                "length": len(data),
                "hashes": {
                    "sha256": sha256_hash,
                    "sha3_256": sha3_hash,
                },
            }

        # 1. Sign Targets metadata
        targets_payload = create_targets_metadata(version=targets_version, targets=targets_dict)
        targets_digest = hash_canonical(targets_payload)
        t_sig, _ = self.km.sign_digest("targets", targets_digest)
        targets_file = {"signed": targets_payload, "signatures": [t_sig]}
        (self.metadata_dir / "targets.json").write_bytes(canonical_json(targets_file))

        # 2. Sign Timestamp metadata
        timestamp_payload = create_timestamp_metadata(version=timestamp_version, targets_meta=targets_payload)
        ts_digest = hash_canonical(timestamp_payload)
        ts_sig, _ = self.km.sign_digest("timestamp", ts_digest)
        timestamp_file = {"signed": timestamp_payload, "signatures": [ts_sig]}
        (self.metadata_dir / "timestamp.json").write_bytes(canonical_json(timestamp_file))