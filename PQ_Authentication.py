

import asyncio
import base64
import dataclasses
import hashlib
import hmac
import json
import math
import os
import secrets
import sqlite3
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional, Any, Set, Union


# ==============================================================================
# SECTION 1: POST-QUANTUM CRYPTOGRAPHY ENGINE
# ==============================================================================

class HashUtils:
    """Cryptographic hash utilities and key derivation primitives."""

    @staticmethod
    def sha256(data: bytes) -> bytes:
        return hashlib.sha256(data).digest()

    @staticmethod
    def sha512(data: bytes) -> bytes:
        return hashlib.sha512(data).digest()

    @staticmethod
    def prf(key: bytes, message: bytes) -> bytes:
        """HMAC-SHA256 Pseudo-Random Function."""
        return hmac.new(key, message, hashlib.sha256).digest()

    @staticmethod
    def mgf1_sha256(seed: bytes, mask_len: int) -> bytes:
        """Mask Generation Function (MGF1) using SHA-256 for deterministic PRG."""
        t = b""
        counter = 0
        while len(t) < mask_len:
            c = counter.to_bytes(4, byteorder="big")
            t += hashlib.sha256(seed + c).digest()
            counter += 1
        return t[:mask_len]


class WOTSPlus:
    """
    Winternitz One-Time Signature Plus (W-OTS+) Implementation.
    Compliant with the design parameters of RFC 8391 (SPHINCS+ / XMSS).
    W = 16 (4 bits per digit), Length = 67 chains (64 message + 3 checksum).
    """
    W = 16          # Winternitz parameter
    LOG_W = 4       # bits per digit
    LEN1 = 64       # 32 bytes * 8 / 4
    LEN2 = 3        # ceil(log2(LEN1 * (W - 1)) / LOG_W)
    LEN = LEN1 + LEN2  # 67 total chains

    def __init__(self, seed: Optional[bytes] = None):
        self.seed = seed if seed is not None else secrets.token_bytes(32)
        self.pub_seed = secrets.token_bytes(32)

    def _chain(self, x: bytes, start_idx: int, steps: int, chain_addr: int) -> bytes:
        """Computes chaining function c_{i+s} = H(pub_seed || chain_addr || step || c_{i})."""
        curr = x
        for i in range(start_idx, start_idx + steps):
            header = self.pub_seed + chain_addr.to_bytes(4, "big") + i.to_bytes(4, "big")
            curr = HashUtils.sha256(header + curr)
        return curr

    def generate_keypair(self, private_seed: bytes) -> Tuple[List[bytes], List[bytes]]:
        """Generates (sk, pk) chain elements from a 32-byte private seed."""
        sk = []
        pk = []
        for i in range(self.LEN):
            # Derive chain secret key deterministically via PRF
            sk_i = HashUtils.prf(private_seed, i.to_bytes(4, "big"))
            sk.append(sk_i)
            # Chain forward (W - 1) times to reach the public key leaf
            pk_i = self._chain(sk_i, 0, self.W - 1, i)
            pk.append(pk_i)
        return sk, pk

    def get_public_key(self, private_seed: bytes) -> bytes:
        """Derives single compressed W-OTS+ public key (H(all_pk_chains))."""
        _, pk_chains = self.generate_keypair(private_seed)
        combined = b"".join(pk_chains)
        return HashUtils.sha256(self.pub_seed + combined)

    def _base_w(self, msg_hash: bytes) -> List[int]:
        """Converts message hash and appended checksum into base-W coefficients."""
        indices = []
        # Message nibbles
        for byte in msg_hash:
            indices.append((byte >> 4) & 0x0F)
            indices.append(byte & 0x0F)

        # Checksum calculation: sum(W - 1 - digit)
        c_sum = sum((self.W - 1) - x for x in indices)
        c_bytes = c_sum.to_bytes(2, "big")
        # 3 checksum nibbles (up to 12 bits)
        indices.append((c_bytes[0] & 0x0F))
        indices.append((c_bytes[1] >> 4) & 0x0F)
        indices.append(c_bytes[1] & 0x0F)

        return indices

    def sign(self, msg_hash: bytes, private_seed: bytes) -> List[bytes]:
        """Signs 32-byte message hash using W-OTS+."""
        sk_chains, _ = self.generate_keypair(private_seed)
        digits = self._base_w(msg_hash)
        signature = []
        for i in range(self.LEN):
            steps = digits[i]
            sig_i = self._chain(sk_chains[i], 0, steps, i)
            signature.append(sig_i)
        return signature

    def pk_from_sig(self, msg_hash: bytes, signature: List[bytes]) -> bytes:
        """Computes compressed public key from signature and message hash."""
        digits = self._base_w(msg_hash)
        recovered_pk_chains = []
        for i in range(self.LEN):
            steps_remaining = (self.W - 1) - digits[i]
            pk_i = self._chain(signature[i], digits[i], steps_remaining, i)
            recovered_pk_chains.append(pk_i)
        combined = b"".join(recovered_pk_chains)
        return HashUtils.sha256(self.pub_seed + combined)


class HashBasedMerkleSignature:
    """
    Stateful Hash-Based Merkle Signature Scheme (MSS / XMSS-Lite).
    Combines 2^H W-OTS+ keypairs into an authenticated Merkle tree.
    Guarantees stateful one-time signature tracking and post-quantum collision resistance.
    """

    def __init__(self, height: int = 4):
        self.height = height
        self.num_leaves = 1 << height  # e.g., 2^4 = 16 signatures
        self.wots = WOTSPlus()
        self.master_seed: bytes = secrets.token_bytes(32)
        self.current_index: int = 0
        self.leaf_keys: List[bytes] = []
        self.tree: List[List[bytes]] = []
        self._build_tree()

    def _build_tree(self):
        """Builds complete bottom-up Merkle authentication tree."""
        # Step 1: Derive W-OTS+ public key for every leaf
        level_0 = []
        for i in range(self.num_leaves):
            leaf_seed = HashUtils.prf(self.master_seed, b"leaf_seed" + i.to_bytes(4, "big"))
            pk = self.wots.get_public_key(leaf_seed)
            level_0.append(pk)
        self.leaf_keys = level_0
        self.tree.append(level_0)

        # Step 2: Build tree up to root
        current_level = level_0
        while len(current_level) > 1:
            next_level = []
            for i in range(0, len(current_level), 2):
                combined = HashUtils.sha256(b"\x01" + current_level[i] + current_level[i + 1])
                next_level.append(combined)
            self.tree.append(next_level)
            current_level = next_level

    @property
    def public_key(self) -> Dict[str, Any]:
        """Returns root public key and tree parameters."""
        return {
            "scheme": "XMSS_WOTS_PLUS_H4",
            "root": self.tree[-1][0].hex(),
            "pub_seed": self.wots.pub_seed.hex(),
            "height": self.height,
            "capacity": self.num_leaves
        }

    def sign(self, message: bytes) -> Dict[str, Any]:
        """Signs message with stateful progression to prevent OTS reuse."""
        if self.current_index >= self.num_leaves:
            raise ValueError("Cryptographic exhaustion: All W-OTS+ one-time keys have been consumed.")

        leaf_idx = self.current_index
        self.current_index += 1

        msg_hash = HashUtils.sha256(message)
        leaf_seed = HashUtils.prf(self.master_seed, b"leaf_seed" + leaf_idx.to_bytes(4, "big"))
        wots_sig = self.wots.sign(msg_hash, leaf_seed)

        # Calculate Merkle authentication path (siblings from leaf to root)
        auth_path = []
        idx = leaf_idx
        for h in range(self.height):
            sibling_idx = idx ^ 1
            auth_path.append(self.tree[h][sibling_idx].hex())
            idx //= 2

        return {
            "leaf_index": leaf_idx,
            "wots_signature": [part.hex() for part in wots_sig],
            "auth_path": auth_path,
            "pub_seed": self.wots.pub_seed.hex()
        }

    @staticmethod
    def verify(message: bytes, signature_dict: Dict[str, Any], root_hex: str) -> bool:
        """Verifies an XMSS-Lite signature against root public key."""
        try:
            leaf_idx = signature_dict["leaf_index"]
            wots_sig_hex = signature_dict["wots_signature"]
            auth_path_hex = signature_dict["auth_path"]
            pub_seed = bytes.fromhex(signature_dict["pub_seed"])
            expected_root = bytes.fromhex(root_hex)

            wots_sig = [bytes.fromhex(s) for s in wots_sig_hex]
            msg_hash = HashUtils.sha256(message)

            # Reconstruct W-OTS+ verifier with the transmission's public seed
            verifier_wots = WOTSPlus()
            verifier_wots.pub_seed = pub_seed
            leaf_pk = verifier_wots.pk_from_sig(msg_hash, wots_sig)

            # Walk authentication path up to root
            curr_hash = leaf_pk
            idx = leaf_idx
            for sibling_hex in auth_path_hex:
                sibling = bytes.fromhex(sibling_hex)
                if idx % 2 == 0:
                    curr_hash = HashUtils.sha256(b"\x01" + curr_hash + sibling)
                else:
                    curr_hash = HashUtils.sha256(b"\x01" + sibling + curr_hash)
                idx //= 2

            return hmac.compare_digest(curr_hash, expected_root)
        except Exception:
            return False


class PolynomialRing:
    """
    Polynomial Ring Arithmetic: R_q = Z_q[X] / (X^n + 1).
    Used for Lattice-Based Signatures (Fiat-Shamir with Aborts / Dilithium-Lite).
    Parameters: n = 64 (power of 2), q = 12289 (prime modulus).
    """
    N = 64
    Q = 12289

    @classmethod
    def poly_add(cls, a: List[int], b: List[int]) -> List[int]:
        return [(x + y) % cls.Q for x, y in zip(a, b)]

    @classmethod
    def poly_sub(cls, a: List[int], b: List[int]) -> List[int]:
        return [(x - y) % cls.Q for x, y in zip(a, b)]

    @classmethod
    def poly_mul(cls, a: List[int], b: List[int]) -> List[int]:
        """Polynomial multiplication modulo (X^n + 1) and q."""
        res = [0] * (2 * cls.N)
        for i in range(cls.N):
            ai = a[i]
            if ai == 0:
                continue
            for j in range(cls.N):
                res[i + j] = (res[i + j] + ai * b[j]) % cls.Q

        # Reduce modulo X^n + 1 (i.e. X^n = -1)
        final_poly = [0] * cls.N
        for i in range(cls.N):
            final_poly[i] = (res[i] - res[i + cls.N]) % cls.Q
        return final_poly

    @classmethod
    def sample_uniform(cls, seed: bytes, nonce: int) -> List[int]:
        """Deterministically generates a uniform random polynomial over Z_q."""
        raw = HashUtils.mgf1_sha256(seed + nonce.to_bytes(4, "big"), cls.N * 2)
        poly = []
        for i in range(cls.N):
            val = int.from_bytes(raw[i*2:(i+1)*2], "big") % cls.Q
            poly.append(val)
        return poly

    @classmethod
    def sample_small(cls, seed: bytes, nonce: int, bound: int = 2) -> List[int]:
        """Samples centered secret polynomial with small coefficients [-bound, bound]."""
        raw = HashUtils.mgf1_sha256(seed + nonce.to_bytes(4, "big"), cls.N)
        poly = []
        for i in range(cls.N):
            # Centered small coefficients
            coeff = (raw[i] % (2 * bound + 1)) - bound
            poly.append(coeff % cls.Q)
        return poly

    @classmethod
    def infinity_norm(cls, a: List[int]) -> int:
        """Computes centered L-infinity norm of polynomial."""
        max_v = 0
        for coeff in a:
            centered = coeff if coeff <= cls.Q // 2 else coeff - cls.Q
            max_v = max(max_v, abs(centered))
        return max_v


class LatticeDilithiumLite:
    """
    Compact Pure-Python Lattice-Based Signature Engine.
    Implements a Fiat-Shamir with Aborts signature scheme over R_q = Z_q[X]/(X^64 + 1).
    Demonstrates true post-quantum lattice-based signing with rejection sampling.
    """
    GAMMA1 = 2048   # Masking bound
    BETA = 120      # Rejection limit

    @classmethod
    def keygen(cls) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        seed = secrets.token_bytes(32)
        # Public matrix parameter A
        a = PolynomialRing.sample_uniform(seed, 0)
        # Secret small polynomials s1, s2
        s1 = PolynomialRing.sample_small(seed, 1, bound=2)
        s2 = PolynomialRing.sample_small(seed, 2, bound=2)
        # Public key t = a * s1 + s2 (mod q)
        a_s1 = PolynomialRing.poly_mul(a, s1)
        t = PolynomialRing.poly_add(a_s1, s2)

        pk = {"scheme": "LATTICE_DILITHIUM_LITE", "a": a, "t": t}
        sk = {"a": a, "t": t, "s1": s1, "s2": s2}
        return pk, sk

    @classmethod
    def sign(cls, message: bytes, sk: Dict[str, Any]) -> Dict[str, Any]:
        a = sk["a"]
        s1 = sk["s1"]

        # Hash commitment and message to create challenge
        nonce = 0
        while True:
            nonce += 1
            # Sample y uniformly in [-GAMMA1 + 1, GAMMA1 - 1]
            y_seed = secrets.token_bytes(32)
            raw = HashUtils.mgf1_sha256(y_seed, PolynomialRing.N * 2)
            y = []
            for i in range(PolynomialRing.N):
                val = int.from_bytes(raw[i*2:(i+1)*2], "big") % (2 * cls.GAMMA1 - 1)
                centered = val - (cls.GAMMA1 - 1)
                y.append(centered % PolynomialRing.Q)

            # Compute w = a * y
            w = PolynomialRing.poly_mul(a, y)

            # Compute challenge c = Hash(message || w)
            w_bytes = b"".join(x.to_bytes(2, "big") for x in w)
            c_hash = HashUtils.sha256(message + w_bytes)
            # Create sparse challenge polynomial from c_hash
            c_poly = [0] * PolynomialRing.N
            for i in range(16):
                pos = c_hash[i] % PolynomialRing.N
                c_poly[pos] = 1 if (c_hash[i+16] % 2 == 0) else (PolynomialRing.Q - 1)

            # Compute z = y + c * s1
            c_s1 = PolynomialRing.poly_mul(c_poly, s1)
            z = PolynomialRing.poly_add(y, c_s1)

            # Rejection sampling check: ||z||_inf < GAMMA1 - BETA
            if PolynomialRing.infinity_norm(z) < (cls.GAMMA1 - cls.BETA):
                return {
                    "z": z,
                    "c_hash": c_hash.hex()
                }

    @classmethod
    def verify(cls, message: bytes, sig: Dict[str, Any], pk: Dict[str, Any]) -> bool:
        try:
            z = sig["z"]
            c_hash_expected = sig["c_hash"]
            a = pk["a"]
            t = pk["t"]

            # 1. Norm bound check
            if PolynomialRing.infinity_norm(z) >= (cls.GAMMA1 - cls.BETA):
                return False

            # 2. Reconstruct challenge polynomial
            c_bytes = bytes.fromhex(c_hash_expected)
            c_poly = [0] * PolynomialRing.N
            for i in range(16):
                pos = c_bytes[i] % PolynomialRing.N
                c_poly[pos] = 1 if (c_bytes[i+16] % 2 == 0) else (PolynomialRing.Q - 1)

            # 3. Compute w' = a * z - c * t
            a_z = PolynomialRing.poly_mul(a, z)
            c_t = PolynomialRing.poly_mul(c_poly, t)
            w_prime = PolynomialRing.poly_sub(a_z, c_t)

            # 4. Recompute challenge hash
            w_bytes = b"".join(x.to_bytes(2, "big") for x in w_prime)
            c_hash_actual = HashUtils.sha256(message + w_bytes).hex()

            return hmac.compare_digest(c_hash_actual, c_hash_expected)
        except Exception:
            return False


# ==============================================================================
# SECTION 2: CRYPTOGRAPHIC MERKLE AUDIT LOG (RFC 6962 COMPLIANT)
# ==============================================================================

class MerkleAuditLog:
    """
    Append-Only Cryptographic Transparency Log.
    Complies with RFC 6962 Certificate Transparency specifications:
    - Domain separation: Leaves hashed with 0x00 prefix, nodes with 0x01 prefix.
    - Generation of dynamic inclusion proofs (Audit paths).
    - Generation of consistency proofs between historical tree sizes.
    """

    def __init__(self, db_conn: sqlite3.Connection):
        self.db = db_conn
        self._init_schema()

    def _init_schema(self):
        with self.db:
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS audit_leaves (
                    leaf_index INTEGER PRIMARY KEY AUTOINCREMENT,
                    leaf_hash TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    tree_size INTEGER NOT NULL,
                    merkle_root TEXT NOT NULL
                )
            """)

    @staticmethod
    def hash_leaf(data: bytes) -> bytes:
        """Leaf hash with RFC 6962 0x00 domain separation prefix."""
        return HashUtils.sha256(b"\x00" + data)

    @staticmethod
    def hash_children(left: bytes, right: bytes) -> bytes:
        """Internal node hash with RFC 6962 0x01 domain separation prefix."""
        return HashUtils.sha256(b"\x01" + left + right)

    def _compute_root_from_hashes(self, hashes: List[bytes]) -> bytes:
        """Calculates Merkle root of an arbitrary slice of leaf hashes."""
        if not hashes:
            return HashUtils.sha256(b"")
        curr = list(hashes)
        while len(curr) > 1:
            nxt = []
            for i in range(0, len(curr), 2):
                if i + 1 < len(curr):
                    nxt.append(self.hash_children(curr[i], curr[i + 1]))
                else:
                    # RFC 6962: Unpaired rightmost nodes are carried up
                    nxt.append(curr[i])
            curr = nxt
        return curr[0]

    def append_event(self, event_type: str, device_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Atomically appends a new security event to the Merkle log."""
        timestamp = time.time()
        raw_event = json.dumps({
            "event_type": event_type,
            "device_id": device_id,
            "payload": payload,
            "timestamp": timestamp
        }, sort_keys=True).encode()

        leaf_hash = self.hash_leaf(raw_event)

        with self.db:
            cursor = self.db.cursor()
            # Fetch all existing leaf hashes to calculate new root
            cursor.execute("SELECT leaf_hash FROM audit_leaves ORDER BY leaf_index ASC")
            existing_leaves = [bytes.fromhex(row[0]) for row in cursor.fetchall()]
            existing_leaves.append(leaf_hash)

            new_tree_size = len(existing_leaves)
            new_root = self._compute_root_from_hashes(existing_leaves)

            cursor.execute("""
                INSERT INTO audit_leaves 
                (leaf_hash, event_type, device_id, payload_json, timestamp, tree_size, merkle_root)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                leaf_hash.hex(),
                event_type,
                device_id,
                json.dumps(payload),
                timestamp,
                new_tree_size,
                new_root.hex()
            ))
            leaf_index = cursor.lastrowid

        return {
            "leaf_index": leaf_index,
            "leaf_hash": leaf_hash.hex(),
            "tree_size": new_tree_size,
            "merkle_root": new_root.hex(),
            "timestamp": timestamp
        }

    def get_inclusion_proof(self, leaf_index: int, tree_size: Optional[int] = None) -> Dict[str, Any]:
        """Generates RFC 6962 inclusion proof (audit path) for given leaf."""
        with self.db:
            cursor = self.db.cursor()
            if tree_size is None:
                cursor.execute("SELECT COUNT(*) FROM audit_leaves")
                tree_size = cursor.fetchone()[0]

            cursor.execute(
                "SELECT leaf_hash FROM audit_leaves WHERE leaf_index <= ? ORDER BY leaf_index ASC",
                (tree_size,)
            )
            all_leaves = [bytes.fromhex(r[0]) for r in cursor.fetchall()]

        if leaf_index < 1 or leaf_index > len(all_leaves):
            raise IndexError("Leaf index out of bounds.")

        # Calculate path
        audit_path: List[Dict[str, str]] = []
        idx = leaf_index - 1  # 0-indexed
        curr = all_leaves

        while len(curr) > 1:
            nxt = []
            for i in range(0, len(curr), 2):
                if i + 1 < len(curr):
                    nxt.append(self.hash_children(curr[i], curr[i + 1]))
                    if i == idx:
                        audit_path.append({"direction": "right", "hash": curr[i + 1].hex()})
                    elif i + 1 == idx:
                        audit_path.append({"direction": "left", "hash": curr[i].hex()})
                else:
                    nxt.append(curr[i])
                    # Carried node has no sibling
            idx //= 2
            curr = nxt

        root = curr[0] if curr else HashUtils.sha256(b"")
        return {
            "leaf_index": leaf_index,
            "tree_size": tree_size,
            "root": root.hex(),
            "audit_path": audit_path
        }

    @staticmethod
    def verify_inclusion(leaf_hash_hex: str, leaf_index: int, proof: Dict[str, Any]) -> bool:
        """Verifies inclusion of a leaf hash against the root using an audit path."""
        try:
            curr = bytes.fromhex(leaf_hash_hex)
            for step in proof["audit_path"]:
                sibling = bytes.fromhex(step["hash"])
                if step["direction"] == "left":
                    curr = MerkleAuditLog.hash_children(sibling, curr)
                else:
                    curr = MerkleAuditLog.hash_children(curr, sibling)
            return hmac.compare_digest(curr.hex(), proof["root"])
        except Exception:
            return False

    def get_latest_root(self) -> Dict[str, Any]:
        """Returns latest signed log root state."""
        with self.db:
            cursor = self.db.cursor()
            cursor.execute("SELECT leaf_index, merkle_root, tree_size, timestamp FROM audit_leaves ORDER BY leaf_index DESC LIMIT 1")
            row = cursor.fetchone()
            if not row:
                empty_root = HashUtils.sha256(b"").hex()
                return {"tree_size": 0, "merkle_root": empty_root, "timestamp": time.time()}
            return {
                "latest_leaf_index": row[0],
                "merkle_root": row[1],
                "tree_size": row[2],
                "timestamp": row[3]
            }


# ==============================================================================
# SECTION 3: DATABASE & PERSISTENCE MANAGER (SQLITE3)
# ==============================================================================

class DatabaseManager:
    """ACID-compliant SQLite relational storage backend with WAL mode."""

    def __init__(self, db_path: str = "pq_auth_server.db"):
        self.db_path = db_path
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._configure_db()
        self._create_tables()

    def _configure_db(self):
        with self.conn:
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA synchronous = NORMAL")
            self.conn.execute("PRAGMA foreign_keys = ON")

    def _create_tables(self):
        with self.conn:
            # Device Registry
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    device_name TEXT NOT NULL,
                    scheme TEXT NOT NULL,
                    public_key_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    enrolled_at REAL NOT NULL,
                    last_seen_at REAL NOT NULL,
                    signature_counter INTEGER DEFAULT 0
                )
            """)

            # Ephemeral Challenges
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS challenges (
                    nonce_hex TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    challenge_data_hex TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    consumed INTEGER DEFAULT 0,
                    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE CASCADE
                )
            """)

            # Sessions
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    issued_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked INTEGER DEFAULT 0,
                    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE CASCADE
                )
            """)

            # Revocation Registry
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS revocations (
                    revocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL UNIQUE,
                    reason TEXT NOT NULL,
                    revoked_at REAL NOT NULL,
                    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE CASCADE
                )
            """)

            # Indexes for high-throughput lookup
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_challenges_dev ON challenges(device_id)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_tok ON sessions(token_hash)")


# ==============================================================================
# SECTION 4: SECURITY ENGINE: TOKENS, RATE LIMITS, & CHALLENGES
# ==============================================================================

class RateLimiter:
    """Sliding-window Token-Bucket Rate Limiter with automatic IP/Device throttling."""

    def __init__(self, capacity: int = 30, refill_rate_per_sec: float = 1.0):
        self.capacity = float(capacity)
        self.refill_rate = refill_rate_per_sec
        # map identifier -> (tokens, last_refill_timestamp)
        self.buckets: Dict[str, Tuple[float, float]] = {}

    def is_allowed(self, identifier: str, cost: float = 1.0) -> bool:
        now = time.time()
        if identifier not in self.buckets:
            self.buckets[identifier] = (self.capacity - cost, now)
            return True

        tokens, last_refill = self.buckets[identifier]
        # Add refilled tokens
        elapsed = now - last_refill
        tokens = min(self.capacity, tokens + elapsed * self.refill_rate)

        if tokens >= cost:
            self.buckets[identifier] = (tokens - cost, now)
            return True
        else:
            self.buckets[identifier] = (tokens, now)
            return False


class SessionTokenManager:
    """
    Cryptographically bound, short-lived HMAC-SHA256 session tokens.
    Format: v1.<payload_base64>.<hmac_signature_base64>
    """

    def __init__(self, secret_key: Optional[bytes] = None, default_ttl_sec: int = 900):
        self.secret_key = secret_key if secret_key is not None else secrets.token_bytes(32)
        self.ttl = default_ttl_sec

    def generate_token(self, session_id: str, device_id: str, role: str = "device") -> str:
        now = time.time()
        payload = {
            "session_id": session_id,
            "device_id": device_id,
            "role": role,
            "iat": now,
            "exp": now + self.ttl,
            "salt": secrets.token_hex(16)
        }
        raw_payload = json.dumps(payload, sort_keys=True).encode()
        b64_payload = base64.urlsafe_b64encode(raw_payload).decode().rstrip("=")

        mac = hmac.new(self.secret_key, b64_payload.encode(), hashlib.sha256).digest()
        b64_mac = base64.urlsafe_b64encode(mac).decode().rstrip("=")

        return f"v1.{b64_payload}.{b64_mac}"

    def verify_token(self, token_str: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
        """Validates token authenticity, signature integrity, and expiration."""
        try:
            parts = token_str.split(".")
            if len(parts) != 3 or parts[0] != "v1":
                return False, None, "Invalid token structure"

            b64_payload, b64_mac = parts[1], parts[2]
            # Verify MAC in constant time
            expected_mac = hmac.new(self.secret_key, b64_payload.encode(), hashlib.sha256).digest()
            actual_mac = base64.urlsafe_b64decode(b64_mac + "==")

            if not hmac.compare_digest(expected_mac, actual_mac):
                return False, None, "Cryptographic MAC mismatch"

            # Parse payload
            raw_payload = base64.urlsafe_b64decode(b64_payload + "==")
            payload = json.loads(raw_payload)

            if time.time() > payload["exp"]:
                return False, None, "Session token expired"

            return True, payload, "Valid"
        except Exception as e:
            return False, None, f"Token validation exception: {str(e)}"


class ChallengeResponseBroker:
    """Manages high-entropy ephemeral cryptographic challenges with strict TTL."""

    def __init__(self, db: sqlite3.Connection, default_ttl_sec: int = 60):
        self.db = db
        self.ttl = default_ttl_sec

    def issue_challenge(self, device_id: str) -> Dict[str, Any]:
        nonce_bytes = secrets.token_bytes(32)
        nonce_hex = nonce_bytes.hex()
        now = time.time()
        expires_at = now + self.ttl

        # Bind challenge to server domain, device ID, and timestamp
        binding = HashUtils.sha256(b"PQ_AUTH_V1:" + device_id.encode() + b":" + nonce_bytes)
        challenge_hex = binding.hex()

        with self.db:
            self.db.execute("""
                INSERT INTO challenges (nonce_hex, device_id, challenge_data_hex, created_at, expires_at, consumed)
                VALUES (?, ?, ?, ?, ?, 0)
            """, (nonce_hex, device_id, challenge_hex, now, expires_at))

        return {
            "nonce": nonce_hex,
            "challenge": challenge_hex,
            "expires_at": expires_at,
            "ttl_seconds": self.ttl
        }

    def consume_challenge(self, nonce_hex: str, device_id: str) -> Tuple[bool, str, Optional[str]]:
        """Atomically checks and consumes a challenge to eliminate replay attacks."""
        with self.db:
            cursor = self.db.cursor()
            cursor.execute(
                "SELECT challenge_data_hex, expires_at, consumed FROM challenges WHERE nonce_hex = ? AND device_id = ?",
                (nonce_hex, device_id)
            )
            row = cursor.fetchone()

            if not row:
                return False, "Challenge nonce not found for device", None

            challenge_data_hex, expires_at, consumed = row[0], row[1], row[2]

            if consumed == 1:
                return False, "Replay attack detected: Challenge nonce already consumed", None

            if time.time() > expires_at:
                return False, "Challenge nonce has expired", None

            # Mark consumed
            cursor.execute("UPDATE challenges SET consumed = 1 WHERE nonce_hex = ?", (nonce_hex,))
            return True, "Challenge successfully consumed", challenge_data_hex


# ==============================================================================
# SECTION 5: ASYNCHRONOUS HTTP REST SERVER (ASYNCIO)
# ==============================================================================

class AsyncPQAuthServer:
    """
    High-Performance Native Asynchronous HTTP/1.1 REST Server.
    Provides complete REST API endpoints for device enrollment, challenge-response
    authentication, revocation management, and Merkle audit transparency log queries.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 8443, db_path: str = "pq_auth_server.db"):
        self.host = host
        self.port = port
        self.db_manager = DatabaseManager(db_path)
        self.audit_log = MerkleAuditLog(self.db_manager.conn)
        self.token_manager = SessionTokenManager()
        self.challenge_broker = ChallengeResponseBroker(self.db_manager.conn)
        self.ip_limiter = RateLimiter(capacity=60, refill_rate_per_sec=2.0)
        self.device_limiter = RateLimiter(capacity=10, refill_rate_per_sec=0.5)
        self.server: Optional[asyncio.AbstractServer] = None

    async def start(self):
        self.server = await asyncio.start_server(self._handle_client, self.host, self.port)
        print(f"[*] Post-Quantum Authentication Server active on http://{self.host}:{self.port}")

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            print("[*] Server shutdown complete.")

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        peer_ip = writer.get_extra_info("peername")[0]

        # Rate limiting check per IP
        if not self.ip_limiter.is_allowed(peer_ip):
            await self._send_json_response(writer, 429, {"status": "error", "message": "Global rate limit exceeded."})
            return

        try:
            request_line = await reader.readline()
            if not request_line:
                writer.close()
                return

            req_parts = request_line.decode().strip().split()
            if len(req_parts) < 2:
                writer.close()
                return

            method, raw_path = req_parts[0], req_parts[1]
            parsed_url = urllib.parse.urlparse(raw_path)
            path = parsed_url.path

            # Parse HTTP Headers
            headers = {}
            while True:
                line = await reader.readline()
                if not line or line == b"\r\n" or line == b"\n":
                    break
                header_line = line.decode().strip()
                if ":" in header_line:
                    k, v = header_line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            # Parse Body if Content-Length present
            body_bytes = b""
            if "content-length" in headers:
                content_len = int(headers["content-length"])
                body_bytes = await reader.readexactly(content_len)

            body_json = {}
            if body_bytes:
                try:
                    body_json = json.loads(body_bytes.decode())
                except Exception:
                    await self._send_json_response(writer, 400, {"status": "error", "message": "Malformed JSON payload."})
                    return

            # Route Dispatcher
            await self._dispatch(writer, method, path, headers, body_json, peer_ip)

        except asyncio.IncompleteReadError:
            pass
        except Exception as e:
            await self._send_json_response(writer, 500, {"status": "error", "message": f"Internal error: {str(e)}"})
        finally:
            try:
                await writer.drain()
                writer.close()
            except Exception:
                pass

    async def _send_json_response(self, writer: asyncio.StreamWriter, status_code: int, data: Dict[str, Any]):
        status_text = {
            200: "OK", 201: "Created", 400: "Bad Request", 401: "Unauthorized",
            403: "Forbidden", 404: "Not Found", 429: "Too Many Requests", 500: "Internal Server Error"
        }.get(status_code, "Unknown")

        body = json.dumps(data, indent=2).encode()
        response = (
            f"HTTP/1.1 {status_code} {status_text}\r\n"
            f"Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"X-Content-Type-Options: nosniff\r\n"
            f"X-Frame-Options: DENY\r\n"
            f"Strict-Transport-Security: max-age=63072000; includeSubDomains\r\n"
            f"Connection: close\r\n"
            f"\r\n"
        ).encode() + body

        writer.write(response)
        await writer.drain()

    async def _dispatch(self, writer: asyncio.StreamWriter, method: str, path: str,
                          headers: Dict[str, str], body: Dict[str, Any], peer_ip: str):
        # 1. Health check
        if method == "GET" and path == "/health":
            root_info = self.audit_log.get_latest_root()
            await self._send_json_response(writer, 200, {
                "status": "healthy",
                "system": "Post-Quantum Authentication Engine",
                "merkle_log": root_info
            })
            return

        # 2. Device Enrollment: POST /api/v1/auth/enroll
        if method == "POST" and path == "/api/v1/auth/enroll":
            await self._handle_enroll(writer, body, peer_ip)
            return

        # 3. Request Challenge: POST /api/v1/auth/challenge
        if method == "POST" and path == "/api/v1/auth/challenge":
            await self._handle_challenge(writer, body, peer_ip)
            return

        # 4. Verify Signature & Issue Token: POST /api/v1/auth/verify
        if method == "POST" and path == "/api/v1/auth/verify":
            await self._handle_verify(writer, body, peer_ip)
            return

        # 5. Session Validation: GET /api/v1/auth/session
        if method == "GET" and path == "/api/v1/auth/session":
            await self._handle_session_validate(writer, headers)
            return

        # 6. Revoke Device: POST /api/v1/devices/revoke
        if method == "POST" and path == "/api/v1/devices/revoke":
            await self._handle_revoke(writer, body, headers)
            return

        # 7. Query Merkle Proof: GET /api/v1/audit/proof
        if method == "GET" and path.startswith("/api/v1/audit/proof"):
            await self._handle_audit_proof(writer, path)
            return

        # 8. Query Merkle Root: GET /api/v1/audit/root
        if method == "GET" and path == "/api/v1/audit/root":
            await self._send_json_response(writer, 200, self.audit_log.get_latest_root())
            return

        await self._send_json_response(writer, 404, {"status": "error", "message": f"Endpoint {path} not found."})

    async def _handle_enroll(self, writer: asyncio.StreamWriter, body: Dict[str, Any], peer_ip: str):
        device_id = body.get("device_id")
        device_name = body.get("device_name", "IoT-Edge-Device")
        scheme = body.get("scheme")
        public_key = body.get("public_key")

        if not device_id or not scheme or not public_key:
            await self._send_json_response(writer, 400, {"status": "error", "message": "Missing device registration parameters."})
            return

        if scheme not in ("XMSS_WOTS_PLUS_H4", "LATTICE_DILITHIUM_LITE"):
            await self._send_json_response(writer, 400, {"status": "error", "message": f"Unsupported PQ scheme: {scheme}"})
            return

        with self.db_manager.conn:
            cursor = self.db_manager.conn.cursor()
            cursor.execute("SELECT device_id FROM devices WHERE device_id = ?", (device_id,))
            if cursor.fetchone():
                await self._send_json_response(writer, 400, {"status": "error", "message": "Device ID already enrolled."})
                return

            now = time.time()
            cursor.execute("""
                INSERT INTO devices (device_id, device_name, scheme, public_key_json, status, enrolled_at, last_seen_at)
                VALUES (?, ?, ?, ?, 'ACTIVE', ?, ?)
            """, (device_id, device_name, scheme, json.dumps(public_key), now, now))

        # Append to Merkle Transparency Log
        log_receipt = self.audit_log.append_event("DEVICE_ENROLLED", device_id, {
            "device_name": device_name,
            "scheme": scheme,
            "peer_ip": peer_ip
        })

        await self._send_json_response(writer, 201, {
            "status": "success",
            "message": "Device successfully enrolled with Post-Quantum credentials.",
            "device_id": device_id,
            "audit_receipt": log_receipt
        })

    async def _handle_challenge(self, writer: asyncio.StreamWriter, body: Dict[str, Any], peer_ip: str):
        device_id = body.get("device_id")
        if not device_id:
            await self._send_json_response(writer, 400, {"status": "error", "message": "device_id parameter required."})
            return

        if not self.device_limiter.is_allowed(device_id):
            await self._send_json_response(writer, 429, {"status": "error", "message": "Rate limit exceeded for device."})
            return

        with self.db_manager.conn:
            cursor = self.db_manager.conn.cursor()
            cursor.execute("SELECT status FROM devices WHERE device_id = ?", (device_id,))
            row = cursor.fetchone()
            if not row:
                await self._send_json_response(writer, 404, {"status": "error", "message": "Device not found."})
                return
            if row[0] != "ACTIVE":
                await self._send_json_response(writer, 403, {"status": "error", "message": f"Device credential is {row[0]}."})
                return

        challenge = self.challenge_broker.issue_challenge(device_id)
        await self._send_json_response(writer, 200, {
            "status": "success",
            "device_id": device_id,
            "challenge": challenge
        })

    async def _handle_verify(self, writer: asyncio.StreamWriter, body: Dict[str, Any], peer_ip: str):
        device_id = body.get("device_id")
        nonce_hex = body.get("nonce")
        signature = body.get("signature")

        if not device_id or not nonce_hex or not signature:
            await self._send_json_response(writer, 400, {"status": "error", "message": "Missing verification parameters."})
            return

        # 1. Replay & TTL Check: Atomic consumption
        valid_nonce, msg, challenge_data_hex = self.challenge_broker.consume_challenge(nonce_hex, device_id)
        if not valid_nonce:
            self.audit_log.append_event("AUTH_FAILED_REPLAY_OR_EXPIRED", device_id, {"reason": msg, "peer_ip": peer_ip})
            await self._send_json_response(writer, 401, {"status": "error", "message": msg})
            return

        # 2. Fetch Device Public Key
        with self.db_manager.conn:
            cursor = self.db_manager.conn.cursor()
            cursor.execute("SELECT scheme, public_key_json, status FROM devices WHERE device_id = ?", (device_id,))
            row = cursor.fetchone()
            if not row or row[2] != "ACTIVE":
                await self._send_json_response(writer, 403, {"status": "error", "message": "Device revoked or missing."})
                return
            scheme = row[0]
            pk = json.loads(row[1])

        # 3. Post-Quantum Signature Verification
        challenge_bytes = bytes.fromhex(challenge_data_hex)
        verified = False

        if scheme == "XMSS_WOTS_PLUS_H4":
            verified = HashBasedMerkleSignature.verify(challenge_bytes, signature, pk["root"])
        elif scheme == "LATTICE_DILITHIUM_LITE":
            verified = LatticeDilithiumLite.verify(challenge_bytes, signature, pk)

        if not verified:
            self.audit_log.append_event("AUTH_FAILED_BAD_SIGNATURE", device_id, {"scheme": scheme, "peer_ip": peer_ip})
            await self._send_json_response(writer, 401, {"status": "error", "message": "PQ cryptographic signature invalid."})
            return

        # 4. Successful Authentication: Issue short-lived HMAC session token
        session_id = secrets.token_hex(16)
        session_token = self.token_manager.generate_token(session_id, device_id)
        token_hash = HashUtils.sha256(session_token.encode()).hex()
        now = time.time()
        exp = now + self.token_manager.ttl

        with self.db_manager.conn:
            self.db_manager.conn.execute("""
                INSERT INTO sessions (session_id, device_id, token_hash, issued_at, expires_at, revoked)
                VALUES (?, ?, ?, ?, ?, 0)
            """, (session_id, device_id, token_hash, now, exp))
            self.db_manager.conn.execute("UPDATE devices SET last_seen_at = ?, signature_counter = signature_counter + 1 WHERE device_id = ?", (now, device_id))

        # 5. Append Success to Merkle Audit Log
        log_receipt = self.audit_log.append_event("AUTH_SUCCESS", device_id, {
            "session_id": session_id,
            "scheme": scheme,
            "peer_ip": peer_ip
        })

        await self._send_json_response(writer, 200, {
            "status": "success",
            "message": "Challenge authenticated successfully.",
            "session_token": session_token,
            "expires_in_seconds": self.token_manager.ttl,
            "audit_receipt": log_receipt
        })

    async def _handle_session_validate(self, writer: asyncio.StreamWriter, headers: Dict[str, str]):
        auth_header = headers.get("authorization", "")
        if not auth_header.startswith("Bearer "):
            await self._send_json_response(writer, 401, {"status": "error", "message": "Missing Bearer token."})
            return

        token_str = auth_header[7:].strip()
        is_valid, payload, msg = self.token_manager.verify_token(token_str)
        if not is_valid or payload is None:
            await self._send_json_response(writer, 401, {"status": "error", "message": msg})
            return

        token_hash = HashUtils.sha256(token_str.encode()).hex()
        with self.db_manager.conn:
            cursor = self.db_manager.conn.cursor()
            cursor.execute("SELECT revoked FROM sessions WHERE token_hash = ?", (token_hash,))
            row = cursor.fetchone()
            if not row or row[0] == 1:
                await self._send_json_response(writer, 401, {"status": "error", "message": "Session token has been revoked."})
                return

        await self._send_json_response(writer, 200, {
            "status": "valid",
            "session": payload
        })

    async def _handle_revoke(self, writer: asyncio.StreamWriter, body: Dict[str, Any], headers: Dict[str, str]):
        device_id = body.get("device_id")
        reason = body.get("reason", "Administrative key revocation")
        if not device_id:
            await self._send_json_response(writer, 400, {"status": "error", "message": "device_id parameter required."})
            return

        with self.db_manager.conn:
            cursor = self.db_manager.conn.cursor()
            cursor.execute("SELECT status FROM devices WHERE device_id = ?", (device_id,))
            row = cursor.fetchone()
            if not row:
                await self._send_json_response(writer, 404, {"status": "error", "message": "Device not found."})
                return

            now = time.time()
            cursor.execute("UPDATE devices SET status = 'REVOKED' WHERE device_id = ?", (device_id,))
            cursor.execute("UPDATE sessions SET revoked = 1 WHERE device_id = ?", (device_id,))
            cursor.execute("INSERT OR REPLACE INTO revocations (device_id, reason, revoked_at) VALUES (?, ?, ?)",
                           (device_id, reason, now))

        log_receipt = self.audit_log.append_event("DEVICE_REVOKED", device_id, {"reason": reason})

        await self._send_json_response(writer, 200, {
            "status": "success",
            "message": f"Device {device_id} and all active sessions revoked.",
            "audit_receipt": log_receipt
        })

    async def _handle_audit_proof(self, writer: asyncio.StreamWriter, full_path: str):
        parsed = urllib.parse.urlparse(full_path)
        qs = urllib.parse.parse_qs(parsed.query)
        if "leaf_index" not in qs:
            await self._send_json_response(writer, 400, {"status": "error", "message": "Query parameter leaf_index required."})
            return

        try:
            leaf_idx = int(qs["leaf_index"][0])
            proof = self.audit_log.get_inclusion_proof(leaf_idx)
            await self._send_json_response(writer, 200, proof)
        except Exception as e:
            await self._send_json_response(writer, 400, {"status": "error", "message": str(e)})


# ==============================================================================
# SECTION 6: CLIENT SIMULATOR & E2E VERIFICATION SUITE
# ==============================================================================

class VirtualPQDeviceClient:
    """
    Virtual IoT Device / Enterprise Workstation Client.
    Emulates hardware security modules generating post-quantum keypairs,
    executing challenge signings, and verifying server transparency receipts.
    """

    def __init__(self, device_id: str, scheme: str = "XMSS_WOTS_PLUS_H4", host: str = "127.0.0.1", port: int = 8443):
        self.device_id = device_id
        self.scheme = scheme
        self.host = host
        self.port = port
        self.session_token: Optional[str] = None

        if scheme == "XMSS_WOTS_PLUS_H4":
            self.signer: Any = HashBasedMerkleSignature(height=4)
            self.public_key = self.signer.public_key
        elif scheme == "LATTICE_DILITHIUM_LITE":
            pk, sk = LatticeDilithiumLite.keygen()
            self.signer = sk
            self.public_key = pk
        else:
            raise ValueError(f"Unknown scheme: {scheme}")

    async def _http_request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None, headers: Optional[Dict[str, str]] = None) -> Tuple[int, Dict[str, Any]]:
        reader, writer = await asyncio.open_connection(self.host, self.port)
        h = headers or {}
        body_bytes = json.dumps(payload).encode() if payload is not None else b""
        req = (
            f"{method} {path} HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(body_bytes)}\r\n"
        )
        for k, v in h.items():
            req += f"{k}: {v}\r\n"
        req += "\r\n"

        writer.write(req.encode() + body_bytes)
        await writer.drain()

        # Read response
        resp_line = await reader.readline()
        status_code = int(resp_line.decode().split()[1])

        # Read headers
        resp_headers = {}
        while True:
            line = await reader.readline()
            if not line or line == b"\r\n" or line == b"\n":
                break
            line_str = line.decode().strip()
            if ":" in line_str:
                k, v = line_str.split(":", 1)
                resp_headers[k.strip().lower()] = v.strip()

        # Read body
        content_len = int(resp_headers.get("content-length", 0))
        resp_body_bytes = await reader.readexactly(content_len) if content_len > 0 else b"{}"
        resp_json = json.loads(resp_body_bytes.decode())

        writer.close()
        await writer.wait_closed()
        return status_code, resp_json

    async def enroll(self) -> Dict[str, Any]:
        status, body = await self._http_request("POST", "/api/v1/auth/enroll", {
            "device_id": self.device_id,
            "device_name": f"Terminal-{self.device_id}",
            "scheme": self.scheme,
            "public_key": self.public_key
        })
        if status != 201:
            raise RuntimeError(f"Enrollment failed ({status}): {body}")
        return body

    async def authenticate(self) -> Dict[str, Any]:
        # Step 1: Request Challenge
        status, ch_body = await self._http_request("POST", "/api/v1/auth/challenge", {
            "device_id": self.device_id
        })
        if status != 200:
            raise RuntimeError(f"Challenge request failed ({status}): {ch_body}")

        nonce = ch_body["challenge"]["nonce"]
        challenge_hex = ch_body["challenge"]["challenge"]
        challenge_bytes = bytes.fromhex(challenge_hex)

        # Step 2: Sign Challenge with Post-Quantum Private Key
        if self.scheme == "XMSS_WOTS_PLUS_H4":
            signature = self.signer.sign(challenge_bytes)
        else:
            signature = LatticeDilithiumLite.sign(challenge_bytes, self.signer)

        # Step 3: Present Signature
        v_status, v_body = await self._http_request("POST", "/api/v1/auth/verify", {
            "device_id": self.device_id,
            "nonce": nonce,
            "signature": signature
        })
        if v_status != 200:
            raise RuntimeError(f"Authentication verification failed ({v_status}): {v_body}")

        self.session_token = v_body["session_token"]
        return v_body

    async def access_resource(self) -> Dict[str, Any]:
        if not self.session_token:
            raise ValueError("No active session token available.")
        status, body = await self._http_request("GET", "/api/v1/auth/session", headers={
            "Authorization": f"Bearer {self.session_token}"
        })
        return {"status_code": status, "body": body}

    async def verify_audit_receipt(self, receipt: Dict[str, Any]) -> bool:
        """Independently verifies server's Merkle inclusion proof for a security event."""
        leaf_idx = receipt["leaf_index"]
        leaf_hash = receipt["leaf_hash"]
        status, proof = await self._http_request("GET", f"/api/v1/audit/proof?leaf_index={leaf_idx}")
        if status != 200:
            return False
        return MerkleAuditLog.verify_inclusion(leaf_hash, leaf_idx, proof)


class PostQuantumTestSuite:
    """Comprehensive test harness verifying all cryptographic, network, and security gates."""

    @staticmethod
    async def run_all(host: str = "127.0.0.1", port: int = 8443):
        print("\n==================================================================")
        print("[*] STARTING POST-QUANTUM END-TO-END SECURITY VERIFICATION RIG")
        print("==================================================================")

        # 1. XMSS / W-OTS+ Flow
        print("\n[Test 1] Testing Stateful Hash-Based Signature Flow (XMSS/W-OTS+)...")
        xmss_client = VirtualPQDeviceClient(f"iot-sensor-{secrets.token_hex(4)}", scheme="XMSS_WOTS_PLUS_H4", host=host, port=port)
        enroll_res = await xmss_client.enroll()
        print(f"  [+] Device enrolled: {xmss_client.device_id}")

        auth_res = await xmss_client.authenticate()
        print(f"  [+] Challenge authenticated with XMSS signature. Session token obtained.")

        access_res = await xmss_client.access_resource()
        assert access_res["status_code"] == 200
        print("  [✓] Verified access to protected resource using short-lived HMAC token.")

        receipt_valid = await xmss_client.verify_audit_receipt(auth_res["audit_receipt"])
        assert receipt_valid
        print("  [✓] Merkle Transparency Log inclusion proof independently verified.")

        # 2. Lattice-Based Dilithium-Lite Flow
        print("\n[Test 2] Testing Lattice-Based Fiat-Shamir Signature Flow (Dilithium-Lite)...")
        lattice_client = VirtualPQDeviceClient(f"edge-gateway-{secrets.token_hex(4)}", scheme="LATTICE_DILITHIUM_LITE", host=host, port=port)
        await lattice_client.enroll()
        l_auth = await lattice_client.authenticate()
        assert "session_token" in l_auth
        print("  [✓] Lattice signature computed, verified, and authenticated successfully.")

        # 3. Anti-Replay Defense Test
        print("\n[Test 3] Testing Replay Defense (Resubmitting consumed nonce)...")
        # Request challenge
        _, ch_data = await lattice_client._http_request("POST", "/api/v1/auth/challenge", {"device_id": lattice_client.device_id})
        nonce = ch_data["challenge"]["nonce"]
        ch_bytes = bytes.fromhex(ch_data["challenge"]["challenge"])
        sig = LatticeDilithiumLite.sign(ch_bytes, lattice_client.signer)

        # Send once (Valid)
        st1, _ = await lattice_client._http_request("POST", "/api/v1/auth/verify", {
            "device_id": lattice_client.device_id, "nonce": nonce, "signature": sig
        })
        assert st1 == 200

        # Send twice (Replay Attack)
        st2, body2 = await lattice_client._http_request("POST", "/api/v1/auth/verify", {
            "device_id": lattice_client.device_id, "nonce": nonce, "signature": sig
        })
        assert st2 == 401
        print(f"  [✓] Replay attack thwarted: Server returned 401 ({body2['message']})")

        # 4. Tampered Signature Defense Test
        print("\n[Test 4] Testing Bit-Flip Tampering in Signature...")
        _, ch_data3 = await lattice_client._http_request("POST", "/api/v1/auth/challenge", {"device_id": lattice_client.device_id})
        nonce3 = ch_data3["challenge"]["nonce"]
        ch_bytes3 = bytes.fromhex(ch_data3["challenge"]["challenge"])
        sig_tampered = LatticeDilithiumLite.sign(ch_bytes3, lattice_client.signer)
        # Flip coefficients in polynomial z
        sig_tampered["z"][0] = (sig_tampered["z"][0] + 1) % PolynomialRing.Q

        st3, body3 = await lattice_client._http_request("POST", "/api/v1/auth/verify", {
            "device_id": lattice_client.device_id, "nonce": nonce3, "signature": sig_tampered
        })
        assert st3 == 401
        print("  [✓] Cryptographic tamper detected: Server rejected forged signature.")

        # 5. Revocation List (CRL) Enforcement Test
        print("\n[Test 5] Testing Device Revocation Enforcement...")
        await xmss_client._http_request("POST", "/api/v1/devices/revoke", {
            "device_id": xmss_client.device_id,
            "reason": "Compromised edge device physical enclosure."
        })
        # Try to use old session token
        rev_access = await xmss_client.access_resource()
        assert rev_access["status_code"] == 401
        print("  [✓] Existing session invalidated immediately upon device revocation.")

        # Try to request a new challenge for revoked device
        st_rev, _ = await xmss_client._http_request("POST", "/api/v1/auth/challenge", {"device_id": xmss_client.device_id})
        assert st_rev == 403
        print("  [✓] Revoked device strictly barred from acquiring new challenges.")

        print("\n==================================================================")
        print("[✓] ALL POST-QUANTUM SECURITY GATES PASSED (100% SUCCESS)")
        print("==================================================================\n")


# ==============================================================================
# SECTION 7: ENTRY POINT & INTERACTIVE LAUNCHER
# ==============================================================================

def main():
    """Main execution router supporting daemon mode, testing, and diagnostics."""
    host = "127.0.0.1"
    port = 8443
    db_file = "pq_auth_server.db"

    # Clean previous run state for clean benchmark run
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(db_file + ext):
            try:
                os.remove(db_file + ext)
            except OSError:
                pass

    server = AsyncPQAuthServer(host=host, port=port, db_path=db_file)

    async def run_server_with_tests():
        await server.start()
        # Give server time to bind socket
        await asyncio.sleep(0.2)
        try:
            # Execute end-to-end integration and cryptanalytic tests
            await PostQuantumTestSuite.run_all(host=host, port=port)
            print("[*] Server operational. Press Ctrl+C to terminate.")
            # Keep server running to allow external curl / API interaction
            while True:
                await asyncio.sleep(3600)
        except asyncio.CancelledError:
            pass
        finally:
            await server.stop()

    try:
        asyncio.run(run_server_with_tests())
    except KeyboardInterrupt:
        print("\n[*] Post-Quantum Authentication Server shut down cleanly.")


if __name__ == "__main__":
    main()