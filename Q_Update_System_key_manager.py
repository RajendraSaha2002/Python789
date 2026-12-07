

import sqlite3
import secrets
from pathlib import Path
from typing import Tuple, Dict, Any
from quantum_update.crypto.Q_Update_System_merkle import MerkleTreeMSS


class KeyExhaustedError(RuntimeError):
    """Raised when an XMSS key has expended all available leaf indices."""


class StatefulKeyManager:
    """
    Manages private Merkle key states using SQLite with immediate transactions
    to enforce strict monotonic index progression.
    """

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        # FIX: Ensure parent directories exist before connecting to SQLite
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        # Extra safety check for directory creation
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = FULL;")
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS xmss_keys (
                    role TEXT PRIMARY KEY,
                    height INTEGER NOT NULL,
                    next_unused_idx INTEGER NOT NULL,
                    max_idx INTEGER NOT NULL,
                    master_seed BLOB NOT NULL,
                    pub_seed BLOB NOT NULL,
                    root_pubkey BLOB NOT NULL
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS signature_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    leaf_idx INTEGER NOT NULL,
                    digest_signed BLOB NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(role, leaf_idx)
                );
            """)

    def generate_key(self, role: str, height: int = 4) -> bytes:
        """Generates a new stateful Merkle key for a specific role and commits it to SQLite."""
        master_seed = secrets.token_bytes(32)
        pub_seed = secrets.token_bytes(32)

        tree = MerkleTreeMSS(height, master_seed, pub_seed)
        root = tree.get_root()
        max_idx = (1 << height) - 1

        with self._get_connection() as conn:
            conn.execute("BEGIN EXCLUSIVE;")
            conn.execute(
                """
                INSERT OR REPLACE INTO xmss_keys
                (role, height, next_unused_idx, max_idx, master_seed, pub_seed, root_pubkey)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (role, height, 0, max_idx, master_seed, pub_seed, root),
            )
            conn.execute("COMMIT;")

        return root

    def sign_digest(self, role: str, message_digest: bytes) -> Tuple[Dict[str, Any], bytes]:
        """
        Atomically acquires the next unused index, signs the digest, increments the index,
        and logs the signature. Guarantees that an OTS leaf is NEVER reused.
        """
        conn = self._get_connection()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            cursor = conn.cursor()

            cursor.execute(
                "SELECT height, next_unused_idx, max_idx, master_seed, pub_seed, root_pubkey "
                "FROM xmss_keys WHERE role = ?;",
                (role,),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"No key found for role: {role}")

            height, next_idx, max_idx, master_seed, pub_seed, root_pubkey = row

            if next_idx > max_idx:
                raise KeyExhaustedError(f"Key for role '{role}' is exhausted ({next_idx} > {max_idx}).")

            # Pre-reserve the index in the audit log to guarantee non-reuse
            cursor.execute(
                "INSERT INTO signature_audit_log (role, leaf_idx, digest_signed) VALUES (?, ?, ?);",
                (role, next_idx, message_digest),
            )

            # Increment the index atomically
            cursor.execute(
                "UPDATE xmss_keys SET next_unused_idx = next_unused_idx + 1 WHERE role = ?;",
                (role,),
            )
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

        # Generate signature in memory using committed state parameters
        tree = MerkleTreeMSS(height, master_seed, pub_seed)
        signature = tree.sign(next_idx, message_digest)
        return signature, root_pubkey

    def get_public_key(self, role: str) -> Tuple[bytes, int]:
        """Retrieves root public key and tree height for a role."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT root_pubkey, height FROM xmss_keys WHERE role = ?;", (role,))
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"No key registered for role: {role}")
            return row[0], row[1]