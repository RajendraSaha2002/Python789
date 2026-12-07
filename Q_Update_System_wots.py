

import hashlib
import struct
from typing import List, Tuple


class WOTSPlus:
    """
    WOTS+ implementation for 256-bit digests with Winternitz parameter w=16.
    Length l_1 = 64 (for 256 bits).
    Length l_2 = 3  (checksum digits).
    Total chain length L = 67.
    """

    W = 16
    LOG_W = 4
    LEN_1 = 64
    LEN_2 = 3
    LEN = LEN_1 + LEN_2  # 67

    @staticmethod
    def _chain(val: bytes, start_idx: int, steps: int, pub_seed: bytes, chain_idx: int) -> bytes:
        """Chaining function F with public seed address randomization."""
        current = val
        for step in range(start_idx, start_idx + steps):
            # Domain-separated chaining: SHA256(current ^ mask || pub_seed || chain_idx || step)
            address = struct.pack(">II", chain_idx, step)
            mask = hashlib.sha256(pub_seed + address).digest()
            masked_val = bytes(a ^ b for a, b in zip(current, mask))
            current = hashlib.sha256(masked_val + pub_seed + address).digest()
        return current

    @staticmethod
    def keygen(seed: bytes, pub_seed: bytes) -> Tuple[List[bytes], bytes]:
        """
        Derives WOTS+ private chains and compresses public endpoints into a 32-byte key.
        """
        priv_chains: List[bytes] = []
        pub_endpoints: List[bytes] = []

        for i in range(WOTSPlus.LEN):
            # Derive deterministic private key leaf using seed
            chain_sk = hashlib.sha256(seed + struct.pack(">I", i)).digest()
            priv_chains.append(chain_sk)
            # Step w-1 times (0 to 15) to calculate public endpoint
            endpoint = WOTSPlus._chain(chain_sk, 0, WOTSPlus.W - 1, pub_seed, i)
            pub_endpoints.append(endpoint)

        # Compress all endpoints into a single 32-byte public key leaf
        pub_key = hashlib.sha256(pub_seed + b"".join(pub_endpoints)).digest()
        return priv_chains, pub_key

    @staticmethod
    def _compute_checksum(chunks: List[int]) -> List[int]:
        """Computes WOTS+ checksum in base w."""
        c = sum(WOTSPlus.W - 1 - val for val in chunks)
        # Convert checksum c into LEN_2 base-w integers
        c_chunks: List[int] = []
        for _ in range(WOTSPlus.LEN_2):
            c_chunks.append(c & (WOTSPlus.W - 1))
            c >>= WOTSPlus.LOG_W
        return c_chunks[::-1]

    @staticmethod
    def sign(priv_chains: List[bytes], message_digest: bytes, pub_seed: bytes) -> List[bytes]:
        """Signs a 32-byte message digest."""
        if len(message_digest) != 32:
            raise ValueError("Digest must be exactly 32 bytes.")

        # Split 256 bits into 64 4-bit nibbles
        chunks: List[int] = []
        for b in message_digest:
            chunks.append((b >> 4) & 0x0F)
            chunks.append(b & 0x0F)

        # Append checksum
        chunks.extend(WOTSPlus._compute_checksum(chunks))

        # Advance each chain to chunks[i] steps
        sig: List[bytes] = []
        for i in range(WOTSPlus.LEN):
            sig_element = WOTSPlus._chain(priv_chains[i], 0, chunks[i], pub_seed, i)
            sig.append(sig_element)

        return sig

    @staticmethod
    def compute_public_key_from_sig(signature: List[bytes], message_digest: bytes, pub_seed: bytes) -> bytes:
        """
        Calculates the candidate public key from a signature and digest.
        """
        if len(signature) != WOTSPlus.LEN or len(message_digest) != 32:
            raise ValueError("Invalid signature or digest format.")

        chunks: List[int] = []
        for b in message_digest:
            chunks.append((b >> 4) & 0x0F)
            chunks.append(b & 0x0F)
        chunks.extend(WOTSPlus._compute_checksum(chunks))

        pub_endpoints: List[bytes] = []
        for i in range(WOTSPlus.LEN):
            steps_needed = (WOTSPlus.W - 1) - chunks[i]
            endpoint = WOTSPlus._chain(signature[i], chunks[i], steps_needed, pub_seed, i)
            pub_endpoints.append(endpoint)

        return hashlib.sha256(pub_seed + b"".join(pub_endpoints)).digest()