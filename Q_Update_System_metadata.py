

import json
import hashlib
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List


def canonical_json(data: Dict[str, Any]) -> bytes:
    """Serializes a dictionary into canonical, deterministic JSON (no spaces, sorted keys)."""
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")


def hash_canonical(data: Dict[str, Any]) -> bytes:
    """Hashes canonical JSON data using SHA-256."""
    return hashlib.sha256(canonical_json(data)).digest()


def create_root_metadata(
    version: int,
    keys: Dict[str, Dict[str, Any]],
    roles: Dict[str, Dict[str, Any]],
    valid_days: int = 365,
) -> Dict[str, Any]:
    """Generates the signed payload for root.json."""
    expires = (datetime.now(timezone.utc) + timedelta(days=valid_days)).isoformat()
    return {
        "_type": "root",
        "spec_version": "1.0",
        "version": version,
        "expires": expires,
        "keys": keys,
        "roles": roles,
    }


def create_targets_metadata(
    version: int,
    targets: Dict[str, Dict[str, Any]],
    valid_days: int = 90,
) -> Dict[str, Any]:
    """Generates the signed payload for targets.json."""
    expires = (datetime.now(timezone.utc) + timedelta(days=valid_days)).isoformat()
    return {
        "_type": "targets",
        "spec_version": "1.0",
        "version": version,
        "expires": expires,
        "targets": targets,
    }


def create_timestamp_metadata(
    version: int,
    targets_meta: Dict[str, Any],
    valid_minutes: int = 60,
) -> Dict[str, Any]:
    """Generates the signed payload for timestamp.json to prevent freeze attacks."""
    expires = (datetime.now(timezone.utc) + timedelta(minutes=valid_minutes)).isoformat()
    return {
        "_type": "timestamp",
        "spec_version": "1.0",
        "version": version,
        "expires": expires,
        "snapshot": {
            "targets_version": targets_meta["version"],
            "targets_hash": hash_canonical(targets_meta).hex(),
        },
    }