

import hashlib
import secrets
from typing import Tuple, List

# Core Ring Parameters
N = 256
Q = 3329
K = 2
ETA = 2


def poly_add(a: List[int], b: List[int]) -> List[int]:
    """Coefficient-wise addition in Z_q."""
    return [(x + y) % Q for x, y in zip(a, b)]


def poly_sub(a: List[int], b: List[int]) -> List[int]:
    """Coefficient-wise subtraction in Z_q."""
    return [(x - y) % Q for x, y in zip(a, b)]


def poly_mul_negacyclic(a: List[int], b: List[int]) -> List[int]:
    """
    Multiplies two polynomials in Z_q[X] / (X^N + 1).
    Optimized negacyclic convolution: X^N = -1 mod (X^N + 1).
    """
    res = [0] * N
    for i in range(N):
        ai = a[i]
        if ai == 0:
            continue
        for j in range(N):
            target = i + j
            if target < N:
                res[target] = (res[target] + ai * b[j]) % Q
            else:
                res[target - N] = (res[target - N] - ai * b[j]) % Q
    return res


def cbd_sample(seed: bytes, nonce: int) -> List[int]:
    """
    Centered Binomial Distribution (CBD) sampling with eta=2.
    Produces noise with zero mean and variance eta/2 = 1.0.
    """
    shake = hashlib.shake_256(seed + bytes([nonce]))
    # eta=2 requires 4 bits per coefficient. 256 coeffs * 4 bits = 128 bytes.
    raw_bytes = shake.digest(128)
    coeffs = []
    for byte in raw_bytes:
        # Lower 4 bits
        b0, b1 = (byte >> 0) & 1, (byte >> 1) & 1
        b2, b3 = (byte >> 2) & 1, (byte >> 3) & 1
        coeffs.append((b0 + b1) - (b2 + b3))
        # Upper 4 bits
        b4, b5 = (byte >> 4) & 1, (byte >> 5) & 1
        b6, b7 = (byte >> 6) & 1, (byte >> 7) & 1
        coeffs.append((b4 + b5) - (b6 + b7))
    return [(c + Q) % Q for c in coeffs]


def sample_matrix_a(seed: bytes, transposed: bool = False) -> List[List[List[int]]]:
    """
    Generates deterministic pseudo-random k x k matrix A in R_q from seed.
    """
    matrix = [[[] for _ in range(K)] for _ in range(K)]
    for i in range(K):
        for j in range(K):
            row, col = (j, i) if transposed else (i, j)
            shake = hashlib.shake_256(seed + bytes([row, col]))
            poly = []
            while len(poly) < N:
                buf = shake.digest(3)
                # Rejection sampling mod Q
                val1 = (buf[0] | ((buf[1] & 0x0F) << 8))
                val2 = ((buf[1] >> 4) | (buf[2] << 4))
                if val1 < Q:
                    poly.append(val1)
                if len(poly) < N and val2 < Q:
                    poly.append(val2)
            matrix[i][j] = poly
    return matrix


def encode_message(msg_32: bytes) -> List[int]:
    """Encodes a 32-byte (256-bit) message into polynomial coefficients (0 or round(Q/2))."""
    coeffs = [0] * N
    for byte_idx, byte in enumerate(msg_32):
        for bit_idx in range(8):
            bit = (byte >> bit_idx) & 1
            coeffs[byte_idx * 8 + bit_idx] = bit * ((Q + 1) // 2)
    return coeffs


def decode_message(coeffs: List[int]) -> bytes:
    """Decodes polynomial coefficients back into a 32-byte message via majority threshold."""
    msg = bytearray(32)
    half_q = Q // 2
    quarter_q = Q // 4
    three_quarter_q = 3 * Q // 4

    for i in range(256):
        c = coeffs[i] % Q
        # Distance to half_q versus distance to 0/Q
        if quarter_q <= c <= three_quarter_q:
            bit = 1
        else:
            bit = 0
        byte_idx = i // 8
        bit_idx = i % 8
        msg[byte_idx] |= (bit << bit_idx)
    return bytes(msg)


def poly_to_bytes(p: List[int]) -> bytes:
    """Serializes a polynomial of 256 coeffs in Z_q (12 bits per coeff)."""
    buf = bytearray()
    for i in range(0, N, 2):
        c0 = p[i] & 0xFFF
        c1 = p[i + 1] & 0xFFF
        buf.append(c0 & 0xFF)
        buf.append(((c0 >> 8) & 0x0F) | ((c1 & 0x0F) << 4))
        buf.append((c1 >> 4) & 0xFF)
    return bytes(buf)


def bytes_to_poly(b: bytes) -> List[int]:
    """Deserializes 384 bytes into a polynomial of 256 coeffs in Z_q."""
    coeffs = [0] * N
    ptr = 0
    for i in range(0, N, 2):
        b0 = b[ptr]
        b1 = b[ptr + 1]
        b2 = b[ptr + 2]
        ptr += 3
        c0 = b0 | ((b1 & 0x0F) << 8)
        c1 = (b1 >> 4) | (b2 << 4)
        coeffs[i] = c0 % Q
        coeffs[i + 1] = c1 % Q
    return coeffs


class LatticeKEM:
    """IND-CCA2 secure Lattice KEM built via the Fujisaki-Okamoto transform."""

    @staticmethod
    def keygen() -> Tuple[bytes, bytes]:
        """
        Generates public key (t_bytes || rho) and private key (s_bytes || pk_bytes).
        """
        rho = secrets.token_bytes(32)
        sigma = secrets.token_bytes(32)

        A = sample_matrix_a(rho, transposed=False)

        # Secret vector s and noise vector e
        s = [cbd_sample(sigma, 0), cbd_sample(sigma, 1)]
        e = [cbd_sample(sigma, 2), cbd_sample(sigma, 3)]

        # t = A * s + e
        t = [poly_add(poly_add(poly_mul_negacyclic(A[0][0], s[0]),
                               poly_mul_negacyclic(A[0][1], s[1])), e[0]),
             poly_add(poly_add(poly_mul_negacyclic(A[1][0], s[0]),
                               poly_mul_negacyclic(A[1][1], s[1])), e[1])]

        pk = poly_to_bytes(t[0]) + poly_to_bytes(t[1]) + rho
        sk = poly_to_bytes(s[0]) + poly_to_bytes(s[1]) + pk
        return pk, sk

    @staticmethod
    def encaps(pk_bytes: bytes) -> Tuple[bytes, bytes]:
        """
        Encapsulates a fresh 256-bit symmetric key against recipient's public key.
        Returns: (ciphertext, shared_key)
        """
        # Parse public key
        t0 = bytes_to_poly(pk_bytes[0:384])
        t1 = bytes_to_poly(pk_bytes[384:768])
        rho = pk_bytes[768:800]
        t = [t0, t1]

        m = secrets.token_bytes(32)
        # Fujisaki-Okamoto: derive randomness r_seed and shared secret K
        h_pk = hashlib.sha3_256(pk_bytes).digest()
        kr = hashlib.sha3_512(m + h_pk).digest()
        shared_key = kr[0:32]
        r_seed = kr[32:64]

        A_T = sample_matrix_a(rho, transposed=True)
        r = [cbd_sample(r_seed, 0), cbd_sample(r_seed, 1)]
        e1 = [cbd_sample(r_seed, 2), cbd_sample(r_seed, 3)]
        e2 = cbd_sample(r_seed, 4)

        # u = A_T * r + e1
        u0 = poly_add(poly_add(poly_mul_negacyclic(A_T[0][0], r[0]),
                               poly_mul_negacyclic(A_T[0][1], r[1])), e1[0])
        u1 = poly_add(poly_add(poly_mul_negacyclic(A_T[1][0], r[0]),
                               poly_mul_negacyclic(A_T[1][1], r[1])), e1[1])

        # v = t^T * r + e2 + encode(m)
        v_inner = poly_add(poly_mul_negacyclic(t[0], r[0]), poly_mul_negacyclic(t[1], r[1]))
        v = poly_add(poly_add(v_inner, e2), encode_message(m))

        ciphertext = poly_to_bytes(u0) + poly_to_bytes(u1) + poly_to_bytes(v)
        return ciphertext, shared_key

    @staticmethod
    def decaps(sk_bytes: bytes, ciphertext: bytes) -> bytes:
        """
        Decapsulates the shared secret using recipient's secret key.
        Enforces CCA-security via re-encryption check.
        """
        s0 = bytes_to_poly(sk_bytes[0:384])
        s1 = bytes_to_poly(sk_bytes[384:768])
        pk_bytes = sk_bytes[768:]
        s = [s0, s1]

        u0 = bytes_to_poly(ciphertext[0:384])
        u1 = bytes_to_poly(ciphertext[384:768])
        v = bytes_to_poly(ciphertext[768:1152])

        # m_noisy = v - s^T * u
        s_dot_u = poly_add(poly_mul_negacyclic(s[0], u0), poly_mul_negacyclic(s[1], u1))
        m_noisy = poly_sub(v, s_dot_u)
        m_prime = decode_message(m_noisy)

        # Re-encrypt to guarantee IND-CCA2 integrity
        h_pk = hashlib.sha3_256(pk_bytes).digest()
        kr = hashlib.sha3_512(m_prime + h_pk).digest()
        candidate_shared_key = kr[0:32]
        candidate_r_seed = kr[32:64]

        rho = pk_bytes[768:800]
        t0 = bytes_to_poly(pk_bytes[0:384])
        t1 = bytes_to_poly(pk_bytes[384:768])
        t = [t0, t1]

        A_T = sample_matrix_a(rho, transposed=True)
        r = [cbd_sample(candidate_r_seed, 0), cbd_sample(candidate_r_seed, 1)]
        e1 = [cbd_sample(candidate_r_seed, 2), cbd_sample(candidate_r_seed, 3)]
        e2 = cbd_sample(candidate_r_seed, 4)

        u0_check = poly_add(poly_add(poly_mul_negacyclic(A_T[0][0], r[0]),
                                     poly_mul_negacyclic(A_T[0][1], r[1])), e1[0])
        u1_check = poly_add(poly_add(poly_mul_negacyclic(A_T[1][0], r[0]),
                                     poly_mul_negacyclic(A_T[1][1], r[1])), e1[1])
        v_inner = poly_add(poly_mul_negacyclic(t[0], r[0]), poly_mul_negacyclic(t[1], r[1]))
        v_check = poly_add(poly_add(v_inner, e2), encode_message(m_prime))

        ct_check = poly_to_bytes(u0_check) + poly_to_bytes(u1_check) + poly_to_bytes(v_check)

        if secrets.compare_digest(ciphertext, ct_check):
            return candidate_shared_key

        # Implicit rejection fallback
        return hashlib.sha3_256(b"REJECTION_SALT" + ciphertext).digest()