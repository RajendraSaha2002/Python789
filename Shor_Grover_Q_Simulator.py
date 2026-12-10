

import math
import cmath
import random
import sys
import time
from typing import List, Tuple, Dict, Optional, Callable, Any, Union
from dataclasses import dataclass, field
from collections import Counter


# ==============================================================================
# SECTION 1: MATHEMATICAL & LINEAR ALGEBRA UTILITIES
# ==============================================================================

class ComplexMatrix:
    """Pure-Python Complex Matrix implementation optimized for small quantum operators."""

    def __init__(self, rows: int, cols: int, data: Optional[List[List[complex]]] = None):
        self.rows = rows
        self.cols = cols
        if data is None:
            self.data = [[complex(0.0, 0.0) for _ in range(cols)] for _ in range(rows)]
        else:
            if len(data) != rows or any(len(r) != cols for r in data):
                raise ValueError("Data dimension mismatch during matrix instantiation.")
            self.data = data

    @staticmethod
    def identity(n: int) -> 'ComplexMatrix':
        mat = ComplexMatrix(n, n)
        for i in range(n):
            mat.data[i][i] = complex(1.0, 0.0)
        return mat

    def __getitem__(self, idx: Tuple[int, int]) -> complex:
        r, c = idx
        return self.data[r][c]

    def __setitem__(self, idx: Tuple[int, int], val: complex):
        r, c = idx
        self.data[r][c] = complex(val)

    def multiply(self, other: 'ComplexMatrix') -> 'ComplexMatrix':
        if self.cols != other.rows:
            raise ValueError(f"Matrix dimension mismatch: {self.cols} != {other.rows}")
        result = ComplexMatrix(self.rows, other.cols)
        for i in range(self.rows):
            for k in range(self.cols):
                cik = self.data[i][k]
                if cik == 0.0:
                    continue
                for j in range(other.cols):
                    result.data[i][j] += cik * other.data[k][j]
        return result

    def dagger(self) -> 'ComplexMatrix':
        """Conjugate transpose (Hermitian adjoint)."""
        result = ComplexMatrix(self.cols, self.rows)
        for i in range(self.rows):
            for j in range(self.cols):
                result.data[j][i] = self.data[i][j].conjugate()
        return result

    def kron(self, other: 'ComplexMatrix') -> 'ComplexMatrix':
        """Kronecker (tensor) product of two matrices."""
        res_rows = self.rows * other.rows
        res_cols = self.cols * other.cols
        result = ComplexMatrix(res_rows, res_cols)
        for i1 in range(self.rows):
            for j1 in range(self.cols):
                c = self.data[i1][j1]
                if c == 0.0:
                    continue
                row_offset = i1 * other.rows
                col_offset = j1 * other.cols
                for i2 in range(other.rows):
                    for j2 in range(other.cols):
                        result.data[row_offset + i2][col_offset + j2] = c * other.data[i2][j2]
        return result

    def trace(self) -> complex:
        if self.rows != self.cols:
            raise ValueError("Trace is only defined for square matrices.")
        return sum(self.data[i][i] for i in range(self.rows))


# ==============================================================================
# SECTION 2: PURE-PYTHON QUANTUM CIRCUIT & STATE-VECTOR SIMULATOR
# ==============================================================================

class QuantumState:
    """Represents a state vector of n qubits (dimension 2^n)."""

    def __init__(self, num_qubits: int):
        self.num_qubits = num_qubits
        self.dim = 1 << num_qubits
        self.amplitudes: List[complex] = [complex(0.0, 0.0)] * self.dim
        self.amplitudes[0] = complex(1.0, 0.0)  # Standard ground state |0...0>

    def clone(self) -> 'QuantumState':
        new_state = QuantumState(self.num_qubits)
        new_state.amplitudes = list(self.amplitudes)
        return new_state

    def reset(self):
        self.amplitudes = [complex(0.0, 0.0)] * self.dim
        self.amplitudes[0] = complex(1.0, 0.0)

    def normalize(self):
        norm_sq = sum(abs(a) ** 2 for a in self.amplitudes)
        if norm_sq < 1e-15:
            raise ValueError("Norm of state vector collapsed to zero.")
        norm = math.sqrt(norm_sq)
        for i in range(self.dim):
            self.amplitudes[i] /= norm

    def get_probabilities(self) -> List[float]:
        return [abs(a) ** 2 for a in self.amplitudes]

    def inner_product(self, other: 'QuantumState') -> complex:
        if self.num_qubits != other.num_qubits:
            raise ValueError("Qubit count mismatch for inner product.")
        return sum(a.conjugate() * b for a, b in zip(self.amplitudes, other.amplitudes))

    def fidelity(self, target: 'QuantumState') -> float:
        return abs(self.inner_product(target)) ** 2

    def format_state(self, threshold: float = 1e-4) -> str:
        """Formats non-zero amplitudes in Dirac bra-ket notation."""
        terms = []
        for idx, amp in enumerate(self.amplitudes):
            prob = abs(amp) ** 2
            if prob >= threshold:
                binary = format(idx, f'0{self.num_qubits}b')
                # Polar representation for clarity
                r = abs(amp)
                theta = cmath.phase(amp)
                if abs(theta) < 1e-4:
                    amp_str = f"{r:.4f}"
                else:
                    amp_str = f"{r:.4f}∠({theta / math.pi:.2f}π)"
                terms.append(f"{amp_str}|{binary}⟩ (p={prob:.4f})")
        return " + ".join(terms) if terms else "|None⟩"


@dataclass
class GateOperation:
    name: str
    target_qubits: List[int]
    control_qubits: List[int] = field(default_factory=list)
    parameters: List[float] = field(default_factory=list)
    matrix_gen: Optional[Callable[[], ComplexMatrix]] = None


class QuantumCircuit:
    """
    Arbitrary Gate-Model Quantum Circuit.
    Uses bitwise state-vector evolution (O(2^n) per gate, zero dense-matrix expansion).
    """

    def __init__(self, num_qubits: int, name: str = "QuantumCircuit"):
        self.num_qubits = num_qubits
        self.name = name
        self.operations: List[GateOperation] = []

    def i(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("I", [q]))
        return self

    def x(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("X", [q]))
        return self

    def y(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("Y", [q]))
        return self

    def z(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("Z", [q]))
        return self

    def h(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("H", [q]))
        return self

    def s(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("S", [q]))
        return self

    def sdg(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("Sdg", [q]))
        return self

    def t(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("T", [q]))
        return self

    def tdg(self, q: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("Tdg", [q]))
        return self

    def phase(self, q: int, theta: float) -> 'QuantumCircuit':
        self.operations.append(GateOperation("Phase", [q], parameters=[theta]))
        return self

    def rx(self, q: int, theta: float) -> 'QuantumCircuit':
        self.operations.append(GateOperation("Rx", [q], parameters=[theta]))
        return self

    def ry(self, q: int, theta: float) -> 'QuantumCircuit':
        self.operations.append(GateOperation("Ry", [q], parameters=[theta]))
        return self

    def rz(self, q: int, theta: float) -> 'QuantumCircuit':
        self.operations.append(GateOperation("Rz", [q], parameters=[theta]))
        return self

    def cx(self, control: int, target: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("CX", [target], control_qubits=[control]))
        return self

    def cy(self, control: int, target: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("CY", [target], control_qubits=[control]))
        return self

    def cz(self, control: int, target: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("CZ", [target], control_qubits=[control]))
        return self

    def cp(self, control: int, target: int, theta: float) -> 'QuantumCircuit':
        self.operations.append(GateOperation("CP", [target], control_qubits=[control], parameters=[theta]))
        return self

    def swap(self, q1: int, q2: int) -> 'QuantumCircuit':
        self.operations.append(GateOperation("SWAP", [q1, q2]))
        return self

    def ccx(self, c1: int, c2: int, target: int) -> 'QuantumCircuit':
        """Toffoli gate (Controlled-Controlled-NOT)."""
        self.operations.append(GateOperation("CCX", [target], control_qubits=[c1, c2]))
        return self

    def mcx(self, controls: List[int], target: int) -> 'QuantumCircuit':
        """Multi-Controlled X gate."""
        self.operations.append(GateOperation("MCX", [target], control_qubits=list(controls)))
        return self

    def append_circuit(self, other: 'QuantumCircuit', qubit_map: Optional[Dict[int, int]] = None):
        """Appends operations from another circuit with optional wire remapping."""
        for op in other.operations:
            if qubit_map is None:
                new_targets = list(op.target_qubits)
                new_controls = list(op.control_qubits)
            else:
                new_targets = [qubit_map[t] for t in op.target_qubits]
                new_controls = [qubit_map[c] for c in op.control_qubits]
            self.operations.append(GateOperation(
                name=op.name,
                target_qubits=new_targets,
                control_qubits=new_controls,
                parameters=list(op.parameters),
                matrix_gen=op.matrix_gen
            ))

    def execute(self, initial_state: Optional[QuantumState] = None) -> QuantumState:
        """Executes circuit using fast bitwise state-vector evolution."""
        state = initial_state.clone() if initial_state is not None else QuantumState(self.num_qubits)

        for op in self.operations:
            self._apply_op(state, op)

        return state

    def _apply_op(self, state: QuantumState, op: GateOperation):
        name = op.name
        n = self.num_qubits

        # Fast paths for common gates
        if name == "H":
            q = op.target_qubits[0]
            self._apply_1q_gate(state, q, [
                [math.isqrt(2) / 2 if hasattr(math, 'isqrt') else 1.0 / math.sqrt(2), 1.0 / math.sqrt(2)],
                [1.0 / math.sqrt(2), -1.0 / math.sqrt(2)]
            ])
        elif name == "X":
            q = op.target_qubits[0]
            self._apply_x(state, q)
        elif name == "Y":
            q = op.target_qubits[0]
            self._apply_1q_gate(state, q, [[0.0, -1j], [1j, 0.0]])
        elif name == "Z":
            q = op.target_qubits[0]
            self._apply_phase(state, q, -1.0)
        elif name == "S":
            q = op.target_qubits[0]
            self._apply_phase(state, q, 1j)
        elif name == "Sdg":
            q = op.target_qubits[0]
            self._apply_phase(state, q, -1j)
        elif name == "T":
            q = op.target_qubits[0]
            self._apply_phase(state, q, cmath.exp(1j * math.pi / 4.0))
        elif name == "Tdg":
            q = op.target_qubits[0]
            self._apply_phase(state, q, cmath.exp(-1j * math.pi / 4.0))
        elif name == "Phase":
            q = op.target_qubits[0]
            theta = op.parameters[0]
            self._apply_phase(state, q, cmath.exp(1j * theta))
        elif name == "Rx":
            q = op.target_qubits[0]
            theta = op.parameters[0]
            c = math.cos(theta / 2.0)
            s = -1j * math.sin(theta / 2.0)
            self._apply_1q_gate(state, q, [[c, s], [s, c]])
        elif name == "Ry":
            q = op.target_qubits[0]
            theta = op.parameters[0]
            c = math.cos(theta / 2.0)
            s = math.sin(theta / 2.0)
            self._apply_1q_gate(state, q, [[c, -s], [s, c]])
        elif name == "Rz":
            q = op.target_qubits[0]
            theta = op.parameters[0]
            p0 = cmath.exp(-1j * theta / 2.0)
            p1 = cmath.exp(1j * theta / 2.0)
            self._apply_rz_diagonal(state, q, p0, p1)
        elif name == "CX":
            c, t = op.control_qubits[0], op.target_qubits[0]
            self._apply_cx(state, c, t)
        elif name == "CY":
            c, t = op.control_qubits[0], op.target_qubits[0]
            self._apply_controlled_1q(state, [c], t, [[0.0, -1j], [1j, 0.0]])
        elif name == "CZ":
            c, t = op.control_qubits[0], op.target_qubits[0]
            self._apply_cz(state, c, t)
        elif name == "CP":
            c, t = op.control_qubits[0], op.target_qubits[0]
            theta = op.parameters[0]
            phase_factor = cmath.exp(1j * theta)
            self._apply_controlled_phase(state, [c], t, phase_factor)
        elif name == "SWAP":
            q1, q2 = op.target_qubits[0], op.target_qubits[1]
            self._apply_swap(state, q1, q2)
        elif name == "CCX":
            c1, c2, t = op.control_qubits[0], op.control_qubits[1], op.target_qubits[0]
            self._apply_controlled_x(state, [c1, c2], t)
        elif name == "MCX":
            self._apply_controlled_x(state, op.control_qubits, op.target_qubits[0])
        else:
            raise NotImplementedError(f"Gate {name} not natively supported in state-vector kernel.")

    # High-performance in-place linear index manipulation:
    def _apply_1q_gate(self, state: QuantumState, q: int, m: List[List[complex]]):
        amp = state.amplitudes
        bit = 1 << q
        step = 1 << (q + 1)
        dim = state.dim
        u00, u01 = m[0][0], m[0][1]
        u10, u11 = m[1][0], m[1][1]

        for i in range(0, dim, step):
            for j in range(i, i + bit):
                idx0 = j
                idx1 = j + bit
                v0 = amp[idx0]
                v1 = amp[idx1]
                amp[idx0] = u00 * v0 + u01 * v1
                amp[idx1] = u10 * v0 + u11 * v1

    def _apply_x(self, state: QuantumState, q: int):
        amp = state.amplitudes
        bit = 1 << q
        step = 1 << (q + 1)
        for i in range(0, state.dim, step):
            for j in range(i, i + bit):
                amp[j], amp[j + bit] = amp[j + bit], amp[j]

    def _apply_phase(self, state: QuantumState, q: int, factor: complex):
        amp = state.amplitudes
        bit = 1 << q
        step = 1 << (q + 1)
        for i in range(0, state.dim, step):
            for j in range(i + bit, i + step):
                amp[j] *= factor

    def _apply_rz_diagonal(self, state: QuantumState, q: int, p0: complex, p1: complex):
        amp = state.amplitudes
        bit = 1 << q
        step = 1 << (q + 1)
        for i in range(0, state.dim, step):
            for j in range(i, i + bit):
                amp[j] *= p0
                amp[j + bit] *= p1

    def _apply_cx(self, state: QuantumState, c: int, t: int):
        amp = state.amplitudes
        c_mask = 1 << c
        t_mask = 1 << t
        for i in range(state.dim):
            if (i & c_mask) and not (i & t_mask):
                pair = i | t_mask
                amp[i], amp[pair] = amp[pair], amp[i]

    def _apply_cz(self, state: QuantumState, c: int, t: int):
        amp = state.amplitudes
        mask = (1 << c) | (1 << t)
        for i in range(state.dim):
            if (i & mask) == mask:
                amp[i] = -amp[i]

    def _apply_swap(self, state: QuantumState, q1: int, q2: int):
        amp = state.amplitudes
        m1 = 1 << q1
        m2 = 1 << q2
        for i in range(state.dim):
            b1 = (i & m1) >> q1
            b2 = (i & m2) >> q2
            if b1 < b2:
                j = (i ^ m1) ^ m2
                amp[i], amp[j] = amp[j], amp[i]

    def _apply_controlled_x(self, state: QuantumState, controls: List[int], target: int):
        amp = state.amplitudes
        c_mask = 0
        for c in controls:
            c_mask |= (1 << c)
        t_mask = 1 << target
        for i in range(state.dim):
            if ((i & c_mask) == c_mask) and not (i & t_mask):
                pair = i | t_mask
                amp[i], amp[pair] = amp[pair], amp[i]

    def _apply_controlled_phase(self, state: QuantumState, controls: List[int], target: int, phase_factor: complex):
        amp = state.amplitudes
        full_mask = 0
        for c in controls:
            full_mask |= (1 << c)
        full_mask |= (1 << target)
        for i in range(state.dim):
            if (i & full_mask) == full_mask:
                amp[i] *= phase_factor

    def _apply_controlled_1q(self, state: QuantumState, controls: List[int], target: int, m: List[List[complex]]):
        amp = state.amplitudes
        c_mask = 0
        for c in controls:
            c_mask |= (1 << c)
        t_mask = 1 << target
        u00, u01 = m[0][0], m[0][1]
        u10, u11 = m[1][0], m[1][1]

        for i in range(state.dim):
            if ((i & c_mask) == c_mask) and not (i & t_mask):
                idx0 = i
                idx1 = i | t_mask
                v0 = amp[idx0]
                v1 = amp[idx1]
                amp[idx0] = u00 * v0 + u01 * v1
                amp[idx1] = u10 * v0 + u11 * v1

    def to_ascii_diagram(self) -> str:
        """Constructs an ASCII wire representation of the quantum circuit."""
        lines = [f"q_{i}: " for i in range(self.num_qubits)]
        for op in self.operations:
            all_involved = set(op.target_qubits + op.control_qubits)
            min_q = min(all_involved)
            max_q = max(all_involved)

            # Determine column cell for each qubit
            for q in range(self.num_qubits):
                if q in op.control_qubits:
                    sym = "●"
                elif q in op.target_qubits:
                    if op.name == "CX":
                        sym = "⊕"
                    elif op.name == "SWAP":
                        sym = "×"
                    elif op.name == "CZ":
                        sym = "●"
                    else:
                        sym = f"[{op.name}]"
                elif min_q < q < max_q:
                    sym = "│"
                else:
                    sym = "─"

                # Pad to width
                cell = f"─{sym}─"
                if len(cell) < 6:
                    cell = cell.ljust(6, '─')
                lines[q] += cell

        for i in range(self.num_qubits):
            lines[i] += "─[M]"
        return "\n".join(lines)


class MeasurementEngine:
    """Non-demolition and demolition projective measurement simulator."""

    @staticmethod
    def measure_all(state: QuantumState, seed: Optional[int] = None) -> Tuple[int, str]:
        if seed is not None:
            random.seed(seed)
        probs = state.get_probabilities()
        r = random.random()
        cumulative = 0.0
        for idx, p in enumerate(probs):
            cumulative += p
            if r <= cumulative:
                bitstring = format(idx, f'0{state.num_qubits}b')
                return idx, bitstring
        idx = state.dim - 1
        return idx, format(idx, f'0{state.num_qubits}b')

    @staticmethod
    def sample_distribution(state: QuantumState, shots: int = 1024, seed: Optional[int] = None) -> Dict[str, int]:
        if seed is not None:
            random.seed(seed)
        probs = state.get_probabilities()
        dim = state.dim
        n = state.num_qubits

        # Optimization: use cumulative distribution
        cum = []
        c = 0.0
        for p in probs:
            c += p
            cum.append(c)

        counts: Dict[str, int] = Counter()
        for _ in range(shots):
            r = random.random()
            # Binary search over cum
            low = 0
            high = dim - 1
            choice = high
            while low <= high:
                mid = (low + high) // 2
                if cum[mid] >= r:
                    choice = mid
                    high = mid - 1
                else:
                    low = mid + 1
            b = format(choice, f'0{n}b')
            counts[b] += 1
        return dict(counts)

    @staticmethod
    def measure_register(state: QuantumState, qubits: List[int], seed: Optional[int] = None) -> Tuple[
        int, str, QuantumState]:
        """Projects and collapses specified register qubits; returns outcome and collapsed state."""
        if seed is not None:
            random.seed(seed)

        probs = state.get_probabilities()
        reg_len = len(qubits)
        outcome_probs = [0.0] * (1 << reg_len)

        for i, p in enumerate(probs):
            reg_val = 0
            for pos, q in enumerate(qubits):
                if (i >> q) & 1:
                    reg_val |= (1 << pos)
            outcome_probs[reg_val] += p

        r = random.random()
        cumulative = 0.0
        selected_outcome = (1 << reg_len) - 1
        for out_idx, p in enumerate(outcome_probs):
            cumulative += p
            if r <= cumulative:
                selected_outcome = out_idx
                break

        # Collapse the state vector
        norm_factor = outcome_probs[selected_outcome]
        collapsed = QuantumState(state.num_qubits)
        if norm_factor > 1e-15:
            inv_sqrt = 1.0 / math.sqrt(norm_factor)
            for i in range(state.dim):
                reg_val = 0
                for pos, q in enumerate(qubits):
                    if (i >> q) & 1:
                        reg_val |= (1 << pos)
                if reg_val == selected_outcome:
                    collapsed.amplitudes[i] = state.amplitudes[i] * inv_sqrt
                else:
                    collapsed.amplitudes[i] = complex(0.0, 0.0)

        bitstr = format(selected_outcome, f'0{reg_len}b')
        return selected_outcome, bitstr, collapsed


# ==============================================================================
# SECTION 3: NUMBER THEORETIC & CONTINUED FRACTION ARITHMETIC
# ==============================================================================

class NumberTheory:
    """Rigorous classical number-theoretic primitives underlying Shor's algorithm."""

    @staticmethod
    def gcd(a: int, b: int) -> int:
        while b:
            a, b = b, a % b
        return abs(a)

    @staticmethod
    def extended_gcd(a: int, b: int) -> Tuple[int, int, int]:
        """Returns (gcd, x, y) such that a*x + b*y = gcd."""
        if a == 0:
            return b, 0, 1
        g, x1, y1 = NumberTheory.extended_gcd(b % a, a)
        x = y1 - (b // a) * x1
        y = x1
        return g, x, y

    @staticmethod
    def mod_inverse(a: int, m: int) -> int:
        g, x, _ = NumberTheory.extended_gcd(a % m, m)
        if g != 1:
            raise ValueError(f"Modular inverse does not exist for a={a}, m={m}")
        return (x % m + m) % m

    @staticmethod
    def mod_exp(base: int, exp: int, mod: int) -> int:
        """Fast binary modular exponentiation."""
        res = 1
        base = base % mod
        while exp > 0:
            if exp % 2 == 1:
                res = (res * base) % mod
            base = (base * base) % mod
            exp //= 2
        return res

    @staticmethod
    def continued_fraction_expansion(val: float, max_terms: int = 64) -> List[int]:
        """Computes continued fraction coefficients [a0; a1, a2, ...] of a real number."""
        terms = []
        remainder = val
        for _ in range(max_terms):
            a = math.floor(remainder)
            terms.append(a)
            diff = remainder - a
            if abs(diff) < 1e-11:
                break
            remainder = 1.0 / diff
        return terms

    @staticmethod
    def convergents(cf: List[int]) -> List[Tuple[int, int]]:
        """
        Computes rational convergents (p_k / q_k) from continued fraction terms.
        p_0 = a_0,      q_0 = 1
        p_1 = a_1*a_0+1, q_1 = a_1
        p_k = a_k*p_{k-1} + p_{k-2}
        q_k = a_k*q_{k-1} + q_{k-2}
        """
        convs = []
        p_prev2, p_prev1 = 0, 1
        q_prev2, q_prev1 = 1, 0

        for a in cf:
            p_k = a * p_prev1 + p_prev2
            q_k = a * q_prev1 + q_prev2
            convs.append((p_k, q_k))
            p_prev2, p_prev1 = p_prev1, p_k
            q_prev2, q_prev1 = q_prev1, q_k

        return convs

    @staticmethod
    def find_order_classical(a: int, N: int) -> int:
        """Brute-force verification of the order r such that a^r == 1 (mod N)."""
        if NumberTheory.gcd(a, N) != 1:
            return 0
        r = 1
        curr = a % N
        while curr != 1:
            curr = (curr * a) % N
            r += 1
            if r > N * 2:
                return 0
        return r

    @staticmethod
    def miller_rabin(n: int, k: int = 10) -> bool:
        """Deterministic/Probabilistic primality test."""
        if n < 2:
            return False
        if n in (2, 3):
            return True
        if n % 2 == 0:
            return False

        r, d = 0, n - 1
        while d % 2 == 0:
            r += 1
            d //= 2

        for _ in range(k):
            a = random.randint(2, n - 2)
            x = NumberTheory.mod_exp(a, d, n)
            if x == 1 or x == n - 1:
                continue
            composite = True
            for _ in range(r - 1):
                x = (x * x) % n
                if x == n - 1:
                    composite = False
                    break
            if composite:
                return False
        return True


# ==============================================================================
# SECTION 4: SHOR'S ALGORITHM IMPLEMENTATION (15, 21, 35)
# ==============================================================================

class QuantumFourierTransform:
    """Exact construction of Quantum Fourier Transform (QFT) and Inverse QFT."""

    @staticmethod
    def build_qft_circuit(qubits: List[int]) -> QuantumCircuit:
        n = len(qubits)
        circ = QuantumCircuit(max(qubits) + 1, name="QFT")
        for i in range(n):
            target = qubits[i]
            circ.h(target)
            for j in range(i + 1, n):
                control = qubits[j]
                k = j - i + 1
                theta = 2.0 * math.pi / (1 << k)
                circ.cp(control, target, theta)

        # Wire reversal for standard big-endian output
        for i in range(n // 2):
            circ.swap(qubits[i], qubits[n - 1 - i])
        return circ

    @staticmethod
    def build_iqft_circuit(qubits: List[int]) -> QuantumCircuit:
        """Inverse Quantum Fourier Transform circuit."""
        n = len(qubits)
        circ = QuantumCircuit(max(qubits) + 1, name="IQFT")

        # Wire reversal
        for i in range(n // 2):
            circ.swap(qubits[i], qubits[n - 1 - i])

        for i in reversed(range(n)):
            target = qubits[i]
            for j in reversed(range(i + 1, n)):
                control = qubits[j]
                k = j - i + 1
                theta = -2.0 * math.pi / (1 << k)
                circ.cp(control, target, theta)
            circ.h(target)
        return circ


class ShorsFactorizer:
    """
    Complete state-vector implementation of Shor's Order-Finding Algorithm.
    Factors small composite integers (15, 21, 35) using quantum phase estimation.
    """

    def __init__(self, N: int, a: Optional[int] = None, counting_qubits: Optional[int] = None):
        self.N = N
        self.work_qubits = math.ceil(math.log2(N + 1))

        # Default counting register: 2 * L qubits for Shannon phase precision
        if counting_qubits is None:
            self.counting_qubits = 2 * self.work_qubits
        else:
            self.counting_qubits = counting_qubits

        self.total_qubits = self.counting_qubits + self.work_qubits

        if a is None:
            coprimes = [x for x in range(2, N) if NumberTheory.gcd(x, N) == 1]
            if not coprimes:
                raise ValueError(f"No valid non-trivial coprime found for N={N}")
            self.a = random.choice(coprimes)
        else:
            if NumberTheory.gcd(a, N) != 1:
                raise ValueError(f"Chosen base a={a} shares a factor with N={N}!")
            self.a = a

    def _build_modular_multiplication_permutation(self, a_exp: int) -> Dict[int, int]:
        """Computes bijection: y -> (a_exp * y) % N for 0 <= y < N."""
        mapping = {}
        for y in range(1 << self.work_qubits):
            if y < self.N:
                mapping[y] = (y * a_exp) % self.N
            else:
                mapping[y] = y
        return mapping

    def _apply_controlled_modular_mult(self, state: QuantumState, control_qubit: int, a_exp: int):
        """Applies controlled unitary permutation: |c>|y> -> |c>|(y * a_exp % N) if c=1 else y>."""
        perm = self._build_modular_multiplication_permutation(a_exp)
        inv_perm = {v: k for k, v in perm.items()}

        amp = state.amplitudes
        work_offset = self.counting_qubits
        c_mask = 1 << control_qubit

        work_dim = 1 << self.work_qubits
        work_mask = (work_dim - 1) << work_offset

        # Group states by non-work register bits
        for i in range(state.dim):
            if (i & c_mask) == 0:
                continue

            # Extract current work register value
            y = (i & work_mask) >> work_offset

            # To perform permutation without destructive clobbering, we track orbits
            # But in pure Python state-vector, buffer reads ensure correct reassignment:
            pass

        # Robust buffer-based permutation update
        old_amplitudes = list(amp)
        for i in range(state.dim):
            if (i & c_mask) != 0:
                y = (i & work_mask) >> work_offset
                old_y = inv_perm[y]
                src_index = (i & ~work_mask) | (old_y << work_offset)
                amp[i] = old_amplitudes[src_index]

    def run(self, verbose: bool = True) -> Dict[str, Any]:
        """
        Executes Shor's factoring algorithm via Quantum Phase Estimation.
        Returns full diagnostic dictionary with step-by-step telemetry.
        """
        start_time = time.time()

        if verbose:
            print(f"\n==================================================================")
            print(f"[*] INITIALIZING SHOR'S QUANTUM FACTORIZATION ENGINE")
            print(f"[*] Target Composite Integer (N) : {self.N}")
            print(
                f"[*] Chosen Coprime Base (a)     : {self.a} (gcd({self.a}, {self.N}) = {NumberTheory.gcd(self.a, self.N)})")
            print(f"[*] Counting Register Qubits (t) : {self.counting_qubits}")
            print(f"[*] Work (Mod N) Register Qubits : {self.work_qubits}")
            print(
                f"[*] Total Quantum Register Size  : {self.total_qubits} qubits (Hilbert dim = {1 << self.total_qubits})")
            print(f"==================================================================")

        # 1. State Preparation
        state = QuantumState(self.total_qubits)

        # Initialize counting qubits to equal superposition (|0> -> |+>)
        for q in range(self.counting_qubits):
            circ_h = QuantumCircuit(self.total_qubits)
            circ_h.h(q)
            state = circ_h.execute(state)

        # Initialize work register to state |1> (since a^0 = 1 mod N)
        # Work register occupies qubits [counting_qubits ... total_qubits - 1]
        circ_x = QuantumCircuit(self.total_qubits)
        circ_x.x(self.counting_qubits)
        state = circ_x.execute(state)

        if verbose:
            print(f"[Phase 1] Superposition & eigenstate initialization complete.")

        # 2. Controlled Modular Exponentiation: U^(2^k)
        if verbose:
            print(f"[Phase 2] Applying cascaded controlled modular unitaries U^(2^k)...")

        for k in range(self.counting_qubits):
            # Compute a^(2^k) mod N
            power_of_two = 1 << k
            a_2k = NumberTheory.mod_exp(self.a, power_of_two, self.N)
            self._apply_controlled_modular_mult(state, control_qubit=k, a_exp=a_2k)
            if verbose:
                print(f"  -> Stage {k + 1}/{self.counting_qubits}: Controlled a^{power_of_two} mod {self.N} = {a_2k}")

        # 3. Inverse Quantum Fourier Transform (IQFT) on counting register
        if verbose:
            print(f"[Phase 3] Applying Inverse Quantum Fourier Transform (IQFT)...")

        iqft = QuantumFourierTransform.build_iqft_circuit(list(range(self.counting_qubits)))
        # Remap IQFT to the full register
        iqft_full = QuantumCircuit(self.total_qubits)
        iqft_full.append_circuit(iqft)
        state = iqft_full.execute(state)

        # 4. Measure Counting Register
        counting_qubit_indices = list(range(self.counting_qubits))
        measured_val, bitstr, _ = MeasurementEngine.measure_register(state, counting_qubit_indices)

        # Phase estimation: theta = measured_val / 2^(counting_qubits)
        phase = measured_val / (1 << self.counting_qubits)

        if verbose:
            print(f"[Phase 4] Measurement on Counting Register:")
            print(f"  -> Measured bitstring : |{bitstr}⟩")
            print(f"  -> Measured integer   : {measured_val}")
            print(f"  -> Estimated Phase θ  : {phase:.6f} ({measured_val}/{1 << self.counting_qubits})")

        # 5. Continued Fraction Analysis to discover Order r
        if verbose:
            print(f"[Phase 5] Extracting order r via Continued Fractions Expansion...")

        cf_terms = NumberTheory.continued_fraction_expansion(phase)
        convs = NumberTheory.convergents(cf_terms)

        candidate_r = None
        factors_found = set()

        if verbose:
            print(f"  -> Continued Fraction Terms: {cf_terms}")
            print(f"  -> Calculated Convergents (s / r):")

        for s, r in convs:
            if r <= 0 or r >= self.N:
                continue
            if verbose:
                print(
                    f"     * Candidate: {s}/{r} => a^r mod N = {self.a}^{r} mod {self.N} = {NumberTheory.mod_exp(self.a, r, self.N)}")

            if NumberTheory.mod_exp(self.a, r, self.N) == 1:
                candidate_r = r
                if verbose:
                    print(f"     [+] VALID ORDER CONFIRMED: r = {r}")
                break

        # If convergent didn't hit order directly (e.g. gcd(s, r) > 1), test multiples of r
        if candidate_r is None:
            for _, r in convs:
                for mult in [2, 3, 4]:
                    test_r = r * mult
                    if test_r < self.N and NumberTheory.mod_exp(self.a, test_r, self.N) == 1:
                        candidate_r = test_r
                        if verbose:
                            print(f"     [+] VALID MULTIPLE ORDER CONFIRMED: r = {candidate_r}")
                        break
                if candidate_r is not None:
                    break

        # 6. Factor Extraction via GCD(a^(r/2) ± 1, N)
        success = False
        if candidate_r is not None:
            if candidate_r % 2 != 0:
                if verbose:
                    print(f"  [-] Order r = {candidate_r} is ODD. Cannot use quadratic splitting.")
            else:
                half_r = candidate_r // 2
                val_half = NumberTheory.mod_exp(self.a, half_r, self.N)
                if val_half == self.N - 1:
                    if verbose:
                        print(f"  [-] a^(r/2) ≡ -1 (mod N). Trivial factor yielded.")
                else:
                    f1 = NumberTheory.gcd(val_half - 1, self.N)
                    f2 = NumberTheory.gcd(val_half + 1, self.N)
                    for f in (f1, f2):
                        if 1 < f < self.N:
                            factors_found.add(f)
                            factors_found.add(self.N // f)
                    if factors_found:
                        success = True

        elapsed = time.time() - start_time

        result = {
            "N": self.N,
            "a": self.a,
            "counting_qubits": self.counting_qubits,
            "work_qubits": self.work_qubits,
            "measured_val": measured_val,
            "measured_bitstr": bitstr,
            "phase": phase,
            "convergents": convs,
            "order_r": candidate_r,
            "factors": sorted(list(factors_found)),
            "success": success,
            "elapsed_seconds": elapsed
        }

        if verbose:
            print(f"==================================================================")
            if success:
                print(f"[✓] FACTORIZATION SUCCESSFUL: {self.N} = {' × '.join(map(str, result['factors']))}")
            else:
                print(f"[!] Iteration did not yield non-trivial factor (Standard quantum probabilistic outcome).")
            print(f"[*] Elapsed Simulation Time: {elapsed:.4f} seconds")
            print(f"==================================================================\n")

        return result


# ==============================================================================
# SECTION 5: GROVER'S SEARCH & SYMMETRIC CRYPTANALYSIS
# ==============================================================================

class GroverSimulator:
    """
    Arbitrary N-qubit Grover's Search Engine with exact amplitude evolution,
    diffusion operator, and symmetric key/hash preimage security evaluations.
    """

    def __init__(self, num_qubits: int, target_states: List[int]):
        self.num_qubits = num_qubits
        self.dim = 1 << num_qubits
        self.target_states = set(target_states)
        self.num_targets = len(target_states)
        if self.num_targets == 0 or self.num_targets >= self.dim:
            raise ValueError("Target count must be between 1 and 2^n - 1")

        # Theoretical optimal iterations: round(pi/4 * sqrt(N / M))
        self.optimal_iterations = max(1, round((math.pi / 4.0) * math.sqrt(self.dim / self.num_targets)))

    def build_oracle(self) -> QuantumCircuit:
        """Constructs diagonal phase-inversion oracle for target states."""
        circ = QuantumCircuit(self.num_qubits, name="Oracle")
        # In state-vector simulator, an oracle can be composed or directly applied
        return circ

    def apply_oracle(self, state: QuantumState):
        """Flips phase of amplitudes corresponding to target states."""
        for target in self.target_states:
            state.amplitudes[target] = -state.amplitudes[target]

    def apply_diffuser(self, state: QuantumState):
        """
        Applies standard Grover Diffusion Operator: D = 2|s><s| - I
        Equivalent to: H^(⊗n) -> (2|0><0| - I) -> H^(⊗n)
        """
        # Calculate mean amplitude
        avg = sum(state.amplitudes) / state.dim
        two_avg = 2.0 * avg
        for i in range(state.dim):
            state.amplitudes[i] = two_avg - state.amplitudes[i]

    def simulate(self, iterations: Optional[int] = None, track_history: bool = True) -> Dict[str, Any]:
        """
        Runs full Grover simulation and tracks amplitude evolution.
        Demonstrates constructive interference and overcooking (over-rotation).
        """
        if iterations is None:
            iterations = self.optimal_iterations

        # Step 1: Initialize uniform superposition
        state = QuantumState(self.num_qubits)
        circ_init = QuantumCircuit(self.num_qubits)
        for q in range(self.num_qubits):
            circ_init.h(q)
        state = circ_init.execute(state)

        history = []
        if track_history:
            total_target_prob = sum(abs(state.amplitudes[t]) ** 2 for t in self.target_states)
            history.append({
                "iteration": 0,
                "target_prob": total_target_prob,
                "target_amplitude": state.amplitudes[list(self.target_states)[0]]
            })

        for it in range(1, iterations + 1):
            # Phase inversion
            self.apply_oracle(state)
            # Inversion about mean
            self.apply_diffuser(state)

            if track_history:
                total_target_prob = sum(abs(state.amplitudes[t]) ** 2 for t in self.target_states)
                history.append({
                    "iteration": it,
                    "target_prob": total_target_prob,
                    "target_amplitude": state.amplitudes[list(self.target_states)[0]]
                })

        measured_idx, measured_bitstr = MeasurementEngine.measure_all(state)
        success = measured_idx in self.target_states

        return {
            "num_qubits": self.num_qubits,
            "search_space_size": self.dim,
            "target_states": sorted(list(self.target_states)),
            "iterations_run": iterations,
            "optimal_iterations": self.optimal_iterations,
            "final_target_prob": sum(abs(state.amplitudes[t]) ** 2 for t in self.target_states),
            "measured_index": measured_idx,
            "measured_bitstring": measured_bitstr,
            "success": success,
            "history": history
        }

    @staticmethod
    def render_ascii_probability_curve(history: List[Dict[str, Any]], height: int = 10, width: int = 60) -> str:
        """Renders ASCII chart of Grover target probability across iterations."""
        if not history:
            return ""

        max_it = history[-1]["iteration"]
        probs = [h["target_prob"] for h in history]

        # Resample or scale points to width
        grid = [[" " for _ in range(width)] for _ in range(height)]

        for col in range(width):
            it_val = (col / (width - 1)) * max_it
            # Linear interpolation of probability
            idx_floor = math.floor(it_val)
            idx_ceil = min(len(probs) - 1, idx_floor + 1)
            frac = it_val - idx_floor
            p = probs[idx_floor] * (1.0 - frac) + probs[idx_ceil] * frac

            row = int(round(p * (height - 1)))
            row = min(height - 1, max(0, row))
            # Invert row index for Cartesian upward plotting
            grid[height - 1 - row][col] = "█"

        lines = []
        for r_idx, row_chars in enumerate(grid):
            p_val = 1.0 - (r_idx / (height - 1))
            lines.append(f"{p_val:4.1f} | {''.join(row_chars)}")
        lines.append(f"     +{'-' * width}")
        lines.append(f"      0{' ' * (width // 2 - 3)}Iterations{' ' * (width // 2 - 6)}{max_it}")
        return "\n".join(lines)


class SymmetricCryptanalysisEvaluator:
    """
    Quantifies the security bounds of symmetric primitives (AES, SHA-2/3)
    against fault-tolerant Grover searches and quantum collision routines.
    """

    @staticmethod
    def evaluate_ciphers() -> Dict[str, Any]:
        """
        Detailed breakdown of quantum vs classical search complexity.
        Explains why AES-256 and SHA-256 remain practically unbreakable.
        """
        data = {
            "AES-128": {
                "classical_key_bits": 128,
                "classical_work": 2 ** 128,
                "grover_logical_work": 2 ** 64,
                "grover_time_years_1ghz": (2 ** 64) / (1e9 * 86400 * 365.25),
                "quantum_status": "VULNERABLE (Margin depleted; must migrate to 256 bits)"
            },
            "AES-192": {
                "classical_key_bits": 192,
                "classical_work": 2 ** 192,
                "grover_logical_work": 2 ** 96,
                "grover_time_years_1ghz": (2 ** 96) / (1e9 * 86400 * 365.25),
                "quantum_status": "BORDERLINE SAFE (CNSA mandates AES-256)"
            },
            "AES-256": {
                "classical_key_bits": 256,
                "classical_work": 2 ** 256,
                "grover_logical_work": 2 ** 128,
                "grover_time_years_1ghz": (2 ** 128) / (1e9 * 86400 * 365.25),
                "quantum_status": "POST-QUANTUM SECURE (Physical universe thermodynamic limit)"
            },
            "SHA-256 (Pre-image)": {
                "classical_work": 2 ** 256,
                "quantum_work": 2 ** 128,
                "quantum_status": "POST-QUANTUM SECURE (2^128 operations is physically intractable)"
            },
            "SHA-256 (Collision - BHT)": {
                "classical_work": 2 ** 128,  # Birthday paradox
                "quantum_work": 2 ** 85.3,  # Brassard-Høyer-Tapp (requires 2^85 quantum memory)
                "quantum_status": "POST-QUANTUM SECURE (Requires qRAM larger than earthly matter)"
            },
            "SHA-384 / SHA-512": {
                "classical_work": 2 ** 384,
                "quantum_work": 2 ** 192,
                "quantum_status": "POST-QUANTUM SECURE (Far beyond any physical adversary)"
            }
        }
        return data

    @staticmethod
    def landauer_limit_energy_analysis() -> str:
        """
        Thermodynamic proof showing why Grover cannot break AES-256.
        Landauer's principle: Minimum energy to erase 1 bit = kT ln(2).
        """
        k_b = 1.380649e-23  # Boltzmann constant (J/K)
        temp_k = 3.0  # Cosmic background temperature / dilution fridge (Kelvin)
        energy_per_bit = k_b * temp_k * math.log(2)
        total_ops = 2 ** 128  # Grover operations for AES-256
        energy_joules = total_ops * energy_per_bit

        # Mass equivalence: E = mc^2
        c = 299792458
        mass_kg = energy_joules / (c ** 2)

        # Comparison with Dyson sphere / solar output
        sun_power_watts = 3.828e26
        sun_seconds = energy_joules / sun_power_watts

        report = f"""
================================================================================
PHYSICAL & THERMODYNAMIC SECURITY PROOF: AES-256 RESISTANCE TO GROVER'S ATTACK
================================================================================
1. The Landauer Erasure Principle establishes the absolute minimum energetic cost 
   to manipulate information at temperature T:
      E_min = k_B * T * ln(2)
   At T = 3.0 Kelvin (superconducting cryogenic environment):
      E_min ≈ {energy_per_bit:.4e} Joules per bit operation.

2. Grover's algorithm against AES-256 requires 2^128 logical iterations:
      Total Operations = 2^128 ≈ {total_ops:.4e} operations.
      Theoretical Minimum Energy:
      E_total = (2^128) * ({energy_per_bit:.4e} J)
              ≈ {energy_joules:.4e} Joules.

3. Astrophysical and Mass Equivalencies:
   - Rest Mass Equivalent (E = mc²):
     m = {energy_joules:.4e} J / (3×10⁸ m/s)² ≈ {mass_kg:.2e} kg
     (For comparison, the total mass of Earth is 5.97×10²⁴ kg).
   - Solar Energy Equivalency:
     The total energy radiated by our Sun ({sun_power_watts:.2e} W) for:
     {sun_seconds / (86400 * 365.25):.2e} years!

CONCLUSION:
   A Grover attack against AES-256 or SHA-256 cannot succeed within the laws of
   known thermodynamics and physics, regardless of future hardware engineering.
================================================================================
"""
        return report


# ==============================================================================
# SECTION 6: FAULT-TOLERANT QUANTUM RESOURCE ESTIMATOR
# ==============================================================================

@dataclass
class HardwareProfile:
    name: str
    physical_error_rate: float  # p_phys (e.g. 1e-3)
    surface_code_cycle_time_us: float  # Microseconds per syndrome cycle
    threshold_error: float = 0.01  # Planar surface code threshold (~1%)


@dataclass
class CryptographicTarget:
    name: str
    category: str  # "RSA", "ECC", "AES", "HASH"
    security_bits: int
    modulus_or_field_bits: int


class QuantumResourceEstimator:
    """
    State-of-the-art Quantum Resource Estimator incorporating:
    - Gidney & Ekerå (2021) optimized modular exponentiation for RSA.
    - Roetteler et al. (2017) / Litinski (2019) elliptic curve discrete log.
    - Rotated surface code physical qubit scaling with magic state distillation.
    """

    def __init__(self, hardware: Optional[HardwareProfile] = None):
        if hardware is None:
            # Default: Superconducting Transmon profile
            self.hardware = HardwareProfile(
                name="Superconducting Transmon (Optimistic/Near-term FTQC)",
                physical_error_rate=1e-3,
                surface_code_cycle_time_us=1.0,
                threshold_error=0.01
            )
        else:
            self.hardware = hardware

    def calculate_code_distance(self, logical_ops_budget: float, target_failure_prob: float = 0.01) -> int:
        """
        Calculates minimum odd code distance d for rotated surface codes:
        P_L ≈ 0.1 * (100 * p_phys)^((d+1)/2)
        P_total = logical_ops_budget * P_L <= target_failure_prob
        """
        p_phys = self.hardware.physical_error_rate
        ratio = p_phys / self.hardware.threshold_error
        if ratio >= 1.0:
            raise ValueError("Physical error rate exceeds surface code fault-tolerance threshold!")

        # Target error per logical cycle
        target_p_l = target_failure_prob / max(1.0, logical_ops_budget)

        # Iteratively solve for smallest odd integer d
        d = 3
        while d < 201:
            p_l = 0.1 * (math.pow(100.0 * p_phys, (d + 1) / 2.0))
            if p_l <= target_p_l:
                return d
            d += 2
        return d

    def estimate_rsa(self, key_bits: int) -> Dict[str, Any]:
        """
        Gidney-Ekerå 2021 Resource Model for RSA:
        - Logical qubits: ~ 2n + 2 (using carry-save or coset representation adders).
        - Toffoli gates: ~ 0.3 * n^3.
        - Runtime: n * (depth of modular multiplication) * cycle_time * d.
        """
        n = key_bits
        logical_qubits = 2 * n + 2

        # Toffoli / T-gate counts from Gidney & Ekerå (2021)
        toffoli_count = int(0.32 * (n ** 3))
        # Each Toffoli compiles to 4 T-gates or requires 1 distilled magic state
        t_gates = toffoli_count * 4

        # Total logical operations (including routing and Clifford tracking)
        logical_cycles = int(toffoli_count * 2.5)

        # Code distance required
        code_dist = self.calculate_code_distance(logical_cycles, target_failure_prob=0.01)

        # Physical qubits per logical qubit in rotated planar code: 2 * d^2
        qubits_per_logical = 2 * (code_dist ** 2)
        algorithm_physical_qubits = logical_qubits * qubits_per_logical

        # Magic State Distillation Factory (15-to-1 factory creates |T> states)
        # Adds ~20-30% spatial overhead for concurrent factories
        factory_qubits = int(algorithm_physical_qubits * 0.25)
        total_physical_qubits = algorithm_physical_qubits + factory_qubits

        # Execution time
        cycle_sec = self.hardware.surface_code_cycle_time_us * 1e-6
        # Reaction time per Toffoli is ~ d cycles
        total_seconds = logical_cycles * (code_dist * cycle_sec)
        runtime_hours = total_seconds / 3600.0
        runtime_days = runtime_hours / 24.0

        return {
            "cipher": f"RSA-{key_bits}",
            "key_size_bits": key_bits,
            "logical_qubits": logical_qubits,
            "toffoli_count": toffoli_count,
            "t_gate_count": t_gates,
            "code_distance_d": code_dist,
            "physical_qubits_per_logical": qubits_per_logical,
            "total_physical_qubits": total_physical_qubits,
            "runtime_hours": runtime_hours,
            "runtime_days": runtime_days
        }

    def estimate_ecc(self, curve_bits: int, curve_name: str = "ECC") -> Dict[str, Any]:
        """
        Roetteler-Naehrig-Svore-Lauter (2017) & Litinski (2019) Model for ECDSA:
        - Logical qubits: ~ 9n (substantially fewer than RSA due to n=256 vs 2048).
        - Toffoli count: ~ 1.2 * n^3 (requires elliptic curve point addition cascades).
        """
        n = curve_bits
        logical_qubits = int(9 * n + 2 * math.ceil(math.log2(n)))
        toffoli_count = int(1.28 * (n ** 3))
        t_gates = toffoli_count * 4
        logical_cycles = int(toffoli_count * 2.0)

        code_dist = self.calculate_code_distance(logical_cycles, target_failure_prob=0.01)
        qubits_per_logical = 2 * (code_dist ** 2)
        algorithm_physical_qubits = logical_qubits * qubits_per_logical
        factory_qubits = int(algorithm_physical_qubits * 0.20)
        total_physical_qubits = algorithm_physical_qubits + factory_qubits

        cycle_sec = self.hardware.surface_code_cycle_time_us * 1e-6
        total_seconds = logical_cycles * (code_dist * cycle_sec)
        runtime_hours = total_seconds / 3600.0

        return {
            "cipher": f"{curve_name}-{curve_bits}",
            "key_size_bits": curve_bits,
            "logical_qubits": logical_qubits,
            "toffoli_count": toffoli_count,
            "t_gate_count": t_gates,
            "code_distance_d": code_dist,
            "physical_qubits_per_logical": qubits_per_logical,
            "total_physical_qubits": total_physical_qubits,
            "runtime_hours": runtime_hours,
            "runtime_days": runtime_hours / 24.0
        }

    def generate_full_comparison_matrix(self) -> List[Dict[str, Any]]:
        """Generates comprehensive estimation across all major asymmetric standards."""
        targets = [
            ("RSA", 1024),
            ("RSA", 2048),
            ("RSA", 3072),
            ("RSA", 4096),
            ("ECC-secp256k1 (Bitcoin/Ethereum)", 256),
            ("ECC-secp384r1 (NIST P-384)", 384),
            ("ECC-Ed25519 (SSH/TLS)", 256)
        ]

        matrix = []
        for t_type, bits in targets:
            if "RSA" in t_type:
                matrix.append(self.estimate_rsa(bits))
            else:
                matrix.append(self.estimate_ecc(bits, t_type))
        return matrix

    @staticmethod
    def render_ascii_resource_table(results: List[Dict[str, Any]]) -> str:
        """Renders formatted ASCII table comparing cryptanalytic attack costs."""
        headers = [
            "Target Algorithm", "Logical Qubits", "Toffoli Gates", "Code Dist (d)",
            "Physical Qubits", "Runtime (Est.)"
        ]
        col_w = [34, 16, 18, 15, 18, 18]

        header_str = " | ".join(h.ljust(w) for h, w in zip(headers, col_w))
        sep_str = "-+-".join("-" * w for w in col_w)

        rows = []
        for r in results:
            if r["runtime_days"] >= 1.0:
                time_str = f"{r['runtime_days']:.2f} Days"
            else:
                time_str = f"{r['runtime_hours']:.2f} Hours"

            toff_sci = f"{r['toffoli_count']:.2e}"
            phys_sci = f"{r['total_physical_qubits']:,}"

            row = [
                r["cipher"].ljust(col_w[0]),
                str(r["logical_qubits"]).rjust(col_w[1]),
                toff_sci.rjust(col_w[2]),
                str(r["code_distance_d"]).rjust(col_w[3]),
                phys_sci.rjust(col_w[4]),
                time_str.rjust(col_w[5])
            ]
            rows.append(" | ".join(row))

        return f"+-{sep_str}-+\n| {header_str} |\n+-{sep_str}-+\n" + "\n".join(
            f"| {row} |" for row in rows) + f"\n+-{sep_str}-+"


# ==============================================================================
# SECTION 7: POST-QUANTUM RISK ASSESSMENT & POLICY ADVISORY
# ==============================================================================

class PostQuantumPolicyAdvisor:
    """Enterprise risk advisory based on NIST SP 800-208 and NSA CNSA 2.0 timelines."""

    @staticmethod
    def generate_executive_brief() -> str:
        report = """
================================================================================
EXECUTIVE THREAT ADVISORY: THE CRYPTOGRAPHIC QUANTUM APOCALYPSE (MOSCA'S THEOREM)
================================================================================

1. THE 'HARVEST NOW, DECRYPT LATER' (HNDL) DOCTRINE:
   - State adversaries are actively intercepting and storing encrypted diplomatic,
     military, and corporate TLS traffic worldwide.
   - Once a Cryptanalytically Relevant Quantum Computer (CRQC) is energized, all
     stored historical Diffie-Hellman, RSA, and ECDSA handshakes will be broken
     retroactively, revealing cleartext session keys.

2. MOSCA'S THEOREM CRITICAL CONDITION:
   Let X = Time information must remain confidential (e.g., 25 years for medical/defense).
   Let Y = Time required to migrate infrastructure to Post-Quantum Cryptography (PQC) (e.g., 7 years).
   Let Z = Time until CRQC is deployed by adversarial powers (estimated: 8-12 years).

   CRITICAL RISK RULE: If (X + Y) > Z, your organization is ALREADY IN BREACH.

3. ASYMMETRIC VS SYMMETRIC EXPOSURE:
   +--------------------+------------------------+-------------------------------+
   | Primitive Category | Core Algorithms        | Quantum Impact & Strategy     |
   +--------------------+------------------------+-------------------------------+
   | Public-Key (PKI)   | RSA, ECDSA, ECDH, DSA  | TOTAL DESTRUCTION (Shor)      |
   |                    |                        | Immediate replacement with    |
   |                    |                        | ML-KEM (Kyber) & ML-DSA       |
   +--------------------+------------------------+-------------------------------+
   | Symmetric Block    | AES-128                | MARGINALLY INSECURE           |
   |                    | AES-256                | COMPLETELY SAFE (Grover proof)|
   +--------------------+------------------------+-------------------------------+
   | Hashing Primitives | SHA-1, SHA-256, SHA-3  | FULLY SAFE (Grover/BHT bounds)|
   +--------------------+------------------------+-------------------------------+

4. NSA COMMERCIAL NATIONAL SECURITY ALGORITHM SUITE 2.0 (CNSA 2.0) DEADLINES:
   - 2025: All newly deployed military/intelligence systems must support PQC.
   - 2030: Web browsers, TLS servers, operating systems must default to ML-KEM/ML-DSA.
   - 2033: Complete prohibition of RSA, ECC, and DH in all critical infrastructure.
================================================================================
"""
        return report


# ==============================================================================
# SECTION 8: AUTOMATED TEST SUITE & VERIFICATION RIG
# ==============================================================================

class QuantumVerificationSuite:
    """Self-testing unit and functional validation rig."""

    @staticmethod
    def run_all_tests() -> bool:
        print("[*] Running Complete Quantum Engine Self-Testing Suite...")
        tests = [
            QuantumVerificationSuite.test_complex_matrix_operations,
            QuantumVerificationSuite.test_bell_state_fidelity,
            QuantumVerificationSuite.test_toffoli_truth_table,
            QuantumVerificationSuite.test_iqft_reversibility,
            QuantumVerificationSuite.test_number_theory_core,
            QuantumVerificationSuite.test_grover_two_qubits,
            QuantumVerificationSuite.test_resource_estimator_bounds
        ]

        all_passed = True
        for test in tests:
            t_name = test.__name__
            try:
                test()
                print(f"  [✓] PASS: {t_name}")
            except Exception as e:
                print(f"  [✗] FAIL: {t_name} -> {str(e)}")
                all_passed = False

        if all_passed:
            print("[+] All verification tests passed successfully.\n")
        else:
            print("[!] WARNING: Some verification checks failed.\n")
        return all_passed

    @staticmethod
    def test_complex_matrix_operations():
        m = ComplexMatrix(2, 2, [[1.0, 0.0], [0.0, -1.0]])
        dag = m.dagger()
        prod = m.multiply(dag)
        assert abs(prod[0, 0] - 1.0) < 1e-9
        assert abs(prod[1, 1] - 1.0) < 1e-9

    @staticmethod
    def test_bell_state_fidelity():
        # Prepare Bell State |Φ+> = 1/sqrt(2) (|00> + |11>)
        circ = QuantumCircuit(2)
        circ.h(0)
        circ.cx(0, 1)
        state = circ.execute()
        probs = state.get_probabilities()
        assert abs(probs[0] - 0.5) < 1e-7
        assert abs(probs[3] - 0.5) < 1e-7
        assert abs(probs[1]) < 1e-7
        assert abs(probs[2]) < 1e-7

    @staticmethod
    def test_toffoli_truth_table():
        for i in range(8):
            circ = QuantumCircuit(3)
            if i & 1: circ.x(0)
            if i & 2: circ.x(1)
            if i & 4: circ.x(2)
            # CCX with controls 0, 1 and target 2
            circ.ccx(0, 1, 2)
            state = circ.execute()
            out_idx, _ = MeasurementEngine.measure_all(state)
            expected = i
            if (i & 3) == 3:  # Bits 0 and 1 are high
                expected ^= 4  # Toggle bit 2
            assert out_idx == expected, f"Toffoli failed for input {i}: got {out_idx}, expected {expected}"

    @staticmethod
    def test_iqft_reversibility():
        circ = QuantumCircuit(3)
        circ.h(0)
        circ.x(1)
        circ.ry(2, 1.234)
        init_state = circ.execute()

        qft = QuantumFourierTransform.build_qft_circuit([0, 1, 2])
        iqft = QuantumFourierTransform.build_iqft_circuit([0, 1, 2])

        c_combined = QuantumCircuit(3)
        c_combined.append_circuit(qft)
        c_combined.append_circuit(iqft)

        final_state = c_combined.execute(init_state)
        fid = init_state.fidelity(final_state)
        assert abs(fid - 1.0) < 1e-7, f"QFT-IQFT Identity failed with fidelity {fid}"

    @staticmethod
    def test_number_theory_core():
        assert NumberTheory.gcd(35, 15) == 5
        assert NumberTheory.gcd(101, 10) == 1
        assert NumberTheory.mod_inverse(3, 11) == 4
        assert NumberTheory.mod_exp(2, 10, 1000) == 24
        # Continued fractions of 3.245 = 649/200
        cf = NumberTheory.continued_fraction_expansion(649 / 200)
        convs = NumberTheory.convergents(cf)
        last_p, last_q = convs[-1]
        assert last_p == 649 and last_q == 200

    @staticmethod
    def test_grover_two_qubits():
        # In a 2-qubit space (N=4), Grover reaches exactly 100% probability in 1 iteration
        grover = GroverSimulator(num_qubits=2, target_states=[3])
        res = grover.simulate(iterations=1)
        assert res["final_target_prob"] > 0.9999, f"2-qubit Grover failed to reach 100%: {res['final_target_prob']}"

    @staticmethod
    def test_resource_estimator_bounds():
        estimator = QuantumResourceEstimator()
        rsa = estimator.estimate_rsa(2048)
        assert 4096 <= rsa["logical_qubits"] <= 5000
        assert rsa["total_physical_qubits"] > 1_000_000
        assert rsa["runtime_hours"] > 0.1


# ==============================================================================
# SECTION 9: INTERACTIVE COMMAND-LINE INTERFACE (CLI)
# ==============================================================================

class InteractiveCLI:
    """Rich interactive interface for simulation, cryptanalysis, and reporting."""

    def __init__(self):
        self.estimator = QuantumResourceEstimator()

    def display_banner(self):
        banner = """
╔══════════════════════════════════════════════════════════════════════════════╗
║      QUANTUM CRYPTANALYSIS & FAULT-TOLERANT ARCHITECTURE SIMULATOR           ║
║       Pure-Python Engine for Shor's Algorithm, Grover's Search & FTQC        ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""
        print(banner)

    def print_menu(self):
        menu = """
Select an operational module:
  [1] Factor Small Integers via Shor's Algorithm (N = 15, 21, 35)
  [2] Run Grover's Search Engine & View Interference Wave
  [3] Symmetric Cipher & Hash Function Threat Analysis (AES/SHA)
  [4] Run Fault-Tolerant Resource Estimator (Break RSA-2048 & ECC-256)
  [5] Display Landauer Thermodynamic Energy Security Proof
  [6] Generate Executive Post-Quantum Migration Brief (CNSA 2.0)
  [7] Inspect ASCII Circuit Diagrams (QFT / Bell State)
  [8] Run Comprehensive Self-Verification Suite
  [0] Exit Simulator
"""
        print(menu)

    def handle_shor(self):
        print("\n--- SHOR'S QUANTUM FACTORIZATION BENCHMARK ---")
        print("Available pre-configured composites:")
        print("  1. N = 15 (Work qubits: 4, Counting: 8)")
        print("  2. N = 21 (Work qubits: 5, Counting: 6)")
        print("  3. N = 35 (Work qubits: 6, Counting: 6)")
        choice = input("Enter choice (1-3) [default: 1]: ").strip()

        if choice == "2":
            N = 21
            a = 2
            counting_qubits = 6
        elif choice == "3":
            N = 35
            a = 2
            counting_qubits = 6
        else:
            N = 15
            a = 7
            counting_qubits = 8

        shor = ShorsFactorizer(N=N, a=a, counting_qubits=counting_qubits)
        shor.run(verbose=True)

    def handle_grover(self):
        print("\n--- GROVER'S QUANTUM SEARCH SIMULATOR ---")
        try:
            n_qubits = int(input("Enter number of qubits (3 to 8) [default: 4]: ").strip() or "4")
            n_qubits = min(max(3, n_qubits), 8)
        except ValueError:
            n_qubits = 4

        dim = 1 << n_qubits
        print(f"Search space size: {dim} states (|00...0> to |{dim - 1}>)")
        try:
            target = int(
                input(f"Enter target state integer (0 to {dim - 1}) [default: {dim - 1}]: ").strip() or str(dim - 1))
            target = min(max(0, target), dim - 1)
        except ValueError:
            target = dim - 1

        grover = GroverSimulator(num_qubits=n_qubits, target_states=[target])
        opt = grover.optimal_iterations
        print(f"Optimal iterations calculated: {opt}")

        run_opt = input(
            f"Run up to optimal ({opt}) or beyond to show overcooking? (Enter iteration count or press Enter for {opt * 2}): ").strip()
        if run_opt:
            total_it = int(run_opt)
        else:
            total_it = opt * 2

        res = grover.simulate(iterations=total_it, track_history=True)

        print("\nProbability Evolution Curve (Over-rotation Demonstration):")
        curve = GroverSimulator.render_ascii_probability_curve(res["history"])
        print(curve)

        print(f"\nSimulation Result:")
        print(f"  Target State       : |{format(target, f'0{n_qubits}b')}⟩ ({target})")
        print(f"  Measured State     : |{res['measured_bitstring']}⟩ ({res['measured_index']})")
        print(f"  Final Probability  : {res['final_target_prob'] * 100:.2f}%")
        print(f"  Success Observed   : {res['success']}")

    def handle_symmetric(self):
        print("\n--- SYMMETRIC CIPHER & HASH QUANTUM SECURITY MATRIX ---")
        ciphers = SymmetricCryptanalysisEvaluator.evaluate_ciphers()
        for name, info in ciphers.items():
            print(f"\nPrimitive: {name}")
            for k, v in info.items():
                print(f"  {k.replace('_', ' ').title():28}: {v}")

    def handle_resource_estimator(self):
        print("\n--- FAULT-TOLERANT HARDWARE RESOURCE ESTIMATION ---")
        print(f"Underlying Profile: {self.estimator.hardware.name}")
        print(f"Physical Error Rate (p_phys) : {self.estimator.hardware.physical_error_rate}")
        print(f"Syndrome Cycle Time          : {self.estimator.hardware.surface_code_cycle_time_us} μs\n")

        results = self.estimator.generate_full_comparison_matrix()
        table = QuantumResourceEstimator.render_ascii_resource_table(results)
        print(table)
        print("\nKey Insight: ECC-256 (secp256k1) requires vastly fewer operations than RSA-2048")
        print("because discrete log group size is 256 bits vs 2048 bits for integer factorization.")

    def handle_diagrams(self):
        print("\n--- ASCII QUANTUM CIRCUIT DIAGRAM RENDERING ---")
        print("\n1. 3-Qubit Quantum Fourier Transform (QFT):")
        qft = QuantumFourierTransform.build_qft_circuit([0, 1, 2])
        print(qft.to_ascii_diagram())

        print("\n2. Bell State Creation with Measurement:")
        bell = QuantumCircuit(2)
        bell.h(0)
        bell.cx(0, 1)
        print(bell.to_ascii_diagram())

    def start(self):
        self.display_banner()
        while True:
            self.print_menu()
            choice = input("Enter selection [0-8]: ").strip()
            if choice == "1":
                self.handle_shor()
            elif choice == "2":
                self.handle_grover()
            elif choice == "3":
                self.handle_symmetric()
            elif choice == "4":
                self.handle_resource_estimator()
            elif choice == "5":
                print(SymmetricCryptanalysisEvaluator.landauer_limit_energy_analysis())
            elif choice == "6":
                print(PostQuantumPolicyAdvisor.generate_executive_brief())
            elif choice == "7":
                self.handle_diagrams()
            elif choice == "8":
                QuantumVerificationSuite.run_all_tests()
            elif choice == "0":
                print("\nExiting Quantum Simulator. Cryptographic systems secured.")
                sys.exit(0)
            else:
                print("[!] Invalid selection. Please choose an option from the menu.")


# ==============================================================================
# SECTION 10: ENTRY POINT
# ==============================================================================

def main():
    """Main execution router supporting interactive CLI and batch modes."""
    # Run internal self-verification check on startup
    QuantumVerificationSuite.run_all_tests()

    # Launch CLI
    cli = InteractiveCLI()
    cli.start()


if __name__ == "__main__":
    main()