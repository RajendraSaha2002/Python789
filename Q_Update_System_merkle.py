

import hashlib
import struct
from typing import List, Dict, Any
from quantum_update.crypto.Q_Update_System_wots import WOTSPlus


class MerkleTreeMSS:
    """
    Fixed-height Merkle Tree Multi-Time Signature Scheme.
    Tree height H produces N = 2^H one-time signatures.
    """

    def __init__(self, height: int, master_seed: bytes, pub_seed: bytes):
        self.height = height
        self.num_leaves = 1 << height
        self.master_seed = master_seed
        self.pub_seed = pub_seed

        # Pre-generate all WOTS+ leaves and build tree
        self.wots_priv_chains: List[List[bytes]] = []
        self.tree: List[List[bytes]] = [[] for _ in range(height + 1)]
        self._build_tree()

    def _hash_nodes(self, left: bytes, right: bytes, level: int, index: int) -> bytes:
        """Domain-separated parent node hashing."""
        prefix = struct.pack(">II", level, index)
        return hashlib.sha256(b"NODE" + self.pub_seed + prefix + left + right).digest()

    def _build_tree(self) -> None:
        """Builds all levels of the Merkle Tree up to the root."""
        # Level 0 (Leaves)
        leaf_hashes: List[bytes] = []
        for idx in range(self.num_leaves):
            leaf_seed = hashlib.sha256(self.master_seed + struct.pack(">I", idx)).digest()
            priv_chains, leaf_pk = WOTSPlus.keygen(leaf_seed, self.pub_seed)
            self.wots_priv_chains.append(priv_chains)
            leaf_hashes.append(leaf_pk)

        self.tree[0] = leaf_hashes

        # Levels 1 to H
        for level in range(1, self.height + 1):
            level_nodes: List[bytes] = []
            prev_nodes = self.tree[level - 1]
            for i in range(0, len(prev_nodes), 2):
                parent = self._hash_nodes(prev_nodes[i], prev_nodes[i + 1], level, i // 2)
                level_nodes.append(parent)
            self.tree[level] = level_nodes

    def get_root(self) -> bytes:
        """Returns the Merkle root (the multi-time public key)."""
        return self.tree[self.height][0]

    def get_auth_path(self, leaf_idx: int) -> List[bytes]:
        """Computes the authentication path (copath / sibling hashes)."""
        auth_path: List[bytes] = []
        idx = leaf_idx
        for level in range(self.height):
            sibling_idx = idx ^ 1
            auth_path.append(self.tree[level][sibling_idx])
            idx >>= 1
        return auth_path

    def sign(self, leaf_idx: int, message_digest: bytes) -> Dict[str, Any]:
        """Signs a digest using leaf index and generates Merkle authentication path."""
        if leaf_idx < 0 or leaf_idx >= self.num_leaves:
            raise IndexError("Leaf index out of bounds for Merkle tree.")

        wots_sig = WOTSPlus.sign(self.wots_priv_chains[leaf_idx], message_digest, self.pub_seed)
        auth_path = self.get_auth_path(leaf_idx)

        return {
            "leaf_idx": leaf_idx,
            "pub_seed": self.pub_seed.hex(),
            "wots_sig": [elem.hex() for elem in wots_sig],
            "auth_path": [elem.hex() for elem in auth_path],
        }

    @staticmethod
    def verify(root_pubkey: bytes, message_digest: bytes, sig_dict: Dict[str, Any], height: int) -> bool:
        """Verifies a Merkle tree signature against the root public key."""
        try:
            leaf_idx = sig_dict["leaf_idx"]
            pub_seed = bytes.fromhex(sig_dict["pub_seed"])
            wots_sig = [bytes.fromhex(s) for s in sig_dict["wots_sig"]]
            auth_path = [bytes.fromhex(a) for a in sig_dict["auth_path"]]

            if len(auth_path) != height or leaf_idx >= (1 << height):
                return False

            # 1. Compute candidate leaf from WOTS+ signature
            candidate_leaf = WOTSPlus.compute_public_key_from_sig(wots_sig, message_digest, pub_seed)

            # 2. Walk up the Merkle authentication path
            current_node = candidate_leaf
            idx = leaf_idx
            for level in range(height):
                sibling = auth_path[level]
                node_idx = idx >> 1
                if idx & 1:  # Current node is right child
                    current_node = hashlib.sha256(
                        b"NODE" + pub_seed + struct.pack(">II", level + 1, node_idx) + sibling + current_node
                    ).digest()
                else:  # Current node is left child
                    current_node = hashlib.sha256(
                        b"NODE" + pub_seed + struct.pack(">II", level + 1, node_idx) + current_node + sibling
                    ).digest()
                idx >>= 1

            return current_node == root_pubkey
        except Exception:
            return False