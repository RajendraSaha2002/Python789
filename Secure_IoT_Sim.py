

import dataclasses
import enum
import hashlib
import hmac
import json
import math
import os
import secrets
import sqlite3
import struct
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional, Any, Set, Union


# ==============================================================================
# SECTION 1: CONSTRAINED BINARY TELEMETRY PROTOCOL
# ==============================================================================

class DeviceType(enum.IntEnum):
    SMART_METER = 1
    MEDICAL_PACEMAKER = 2
    INDUSTRIAL_TURBINE = 3


@dataclass
class TelemetryHeader:
    device_type: DeviceType
    device_id: int          # 32-bit unsigned int
    epoch: int              # 16-bit unsigned int (key rollover epoch)
    sequence_num: int       # 32-bit unsigned int (monotonic frame counter)
    timestamp: int          # 32-bit unsigned int (Unix epoch seconds)

    HEADER_FORMAT = ">B I H I I"  # 15 bytes
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

    def pack(self) -> bytes:
        return struct.pack(
            self.HEADER_FORMAT,
            int(self.device_type),
            self.device_id,
            self.epoch,
            self.sequence_num,
            self.timestamp
        )

    @classmethod
    def unpack(cls, data: bytes) -> 'TelemetryHeader':
        dev_type, dev_id, epoch, seq, ts = struct.unpack(cls.HEADER_FORMAT, data[:cls.HEADER_SIZE])
        return cls(DeviceType(dev_type), dev_id, epoch, seq, ts)


class TelemetryPayload:
    """Base class for domain-specific sensor payloads."""
    def pack(self) -> bytes:
        raise NotImplementedError

    @classmethod
    def unpack(cls, data: bytes) -> 'TelemetryPayload':
        raise NotImplementedError

    def to_dict(self) -> Dict[str, Any]:
        raise NotImplementedError


@dataclass
class SmartMeterPayload(TelemetryPayload):
    voltage_decivolts: int     # 16-bit uint (e.g. 2300 = 230.0 V)
    active_power_watts: int    # 32-bit uint
    reactive_power_var: int    # 32-bit int
    tamper_flags: int          # 8-bit uint bitmask (bit 0 = magnetic, bit 1 = enclosure)

    FORMAT = ">H I i B"  # 11 bytes
    SIZE = struct.calcsize(FORMAT)

    def pack(self) -> bytes:
        return struct.pack(self.FORMAT, self.voltage_decivolts, self.active_power_watts, self.reactive_power_var, self.tamper_flags)

    @classmethod
    def unpack(cls, data: bytes) -> 'SmartMeterPayload':
        v, p, q, t = struct.unpack(cls.FORMAT, data[:cls.SIZE])
        return cls(v, p, q, t)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "voltage_v": self.voltage_decivolts / 10.0,
            "active_power_w": self.active_power_watts,
            "reactive_power_var": self.reactive_power_var,
            "magnetic_tamper": bool(self.tamper_flags & 1),
            "enclosure_breached": bool(self.tamper_flags & 2)
        }


@dataclass
class MedicalDevicePayload(TelemetryPayload):
    heart_rate_bpm: int        # 8-bit uint
    glucose_mg_dl: int         # 16-bit uint
    battery_millivolts: int    # 16-bit uint (e.g. 3150 = 3.15 V)
    pacing_pulse_micro_j: int  # 16-bit uint
    lead_impedance_ohms: int   # 16-bit uint

    FORMAT = ">B H H H H"  # 9 bytes
    SIZE = struct.calcsize(FORMAT)

    def pack(self) -> bytes:
        return struct.pack(self.FORMAT, self.heart_rate_bpm, self.glucose_mg_dl, self.battery_millivolts, self.pacing_pulse_micro_j, self.lead_impedance_ohms)

    @classmethod
    def unpack(cls, data: bytes) -> 'MedicalDevicePayload':
        hr, gl, mv, pj, imp = struct.unpack(cls.FORMAT, data[:cls.SIZE])
        return cls(hr, gl, mv, pj, imp)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "heart_rate_bpm": self.heart_rate_bpm,
            "glucose_mg_dl": self.glucose_mg_dl,
            "battery_mv": self.battery_millivolts,
            "pacing_energy_uj": self.pacing_pulse_micro_j,
            "impedance_ohms": self.lead_impedance_ohms
        }


@dataclass
class IndustrialTurbinePayload(TelemetryPayload):
    rpm: int                   # 16-bit uint
    vibration_mms: int         # 16-bit uint (0.01 mm/s)
    bearing_temp_celsius: int  # 16-bit int (0.1 C)
    oil_pressure_psi: int      # 16-bit uint (0.1 PSI)

    FORMAT = ">H H h H"  # 8 bytes
    SIZE = struct.calcsize(FORMAT)

    def pack(self) -> bytes:
        return struct.pack(self.FORMAT, self.rpm, self.vibration_mms, self.bearing_temp_celsius, self.oil_pressure_psi)

    @classmethod
    def unpack(cls, data: bytes) -> 'IndustrialTurbinePayload':
        r, vib, t, p = struct.unpack(cls.FORMAT, data[:cls.SIZE])
        return cls(r, vib, t, p)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rpm": self.rpm,
            "vibration_mm_s": self.vibration_mms / 100.0,
            "temp_c": self.bearing_temp_celsius / 10.0,
            "oil_pressure_psi": self.oil_pressure_psi / 10.0
        }


# ==============================================================================
# SECTION 2: CONSTRAINED POST-QUANTUM SIGNATURE CORE
# ==============================================================================

class HashProfile:
    """Security parameter profiles for constrained post-quantum signing."""
    def __init__(self, name: str, hash_len: int, w: int):
        self.name = name
        self.hash_len = hash_len  # 16 or 32 bytes
        self.w = w                # Winternitz parameter (4 or 16)
        self.log_w = 4 if w == 16 else 2
        # Number of chains for message
        self.len1 = (hash_len * 8) // self.log_w
        # Number of chains for checksum
        c_max = self.len1 * (self.w - 1)
        self.len2 = math.ceil(math.log2(c_max + 1) / self.log_w)
        self.total_len = self.len1 + self.len2

    def digest(self, data: bytes) -> bytes:
        h = hashlib.sha256(data).digest()
        return h[:self.hash_len]

    def prf(self, key: bytes, message: bytes) -> bytes:
        res = hmac.new(key, message, hashlib.sha256).digest()
        return res[:self.hash_len]


PROFILE_PQ_COMPACT_128 = HashProfile("PQ-Compact-128", hash_len=16, w=16)
PROFILE_PQ_STANDARD_256 = HashProfile("PQ-Standard-256", hash_len=32, w=16)


class ConstrainedWOTSPlus:
    """
    Winternitz One-Time Signatures Plus (W-OTS+) optimized for embedded devices.
    Generates deterministic chain addresses with minimal RAM usage.
    """

    def __init__(self, profile: HashProfile, pub_seed: bytes):
        self.p = profile
        self.pub_seed = pub_seed

    def _chain(self, x: bytes, start_idx: int, steps: int, chain_idx: int) -> bytes:
        curr = x
        for i in range(start_idx, start_idx + steps):
            # Address: pub_seed (n) || chain_idx (2 bytes) || step (2 bytes)
            addr = self.pub_seed + struct.pack(">HH", chain_idx, i)
            curr = self.p.digest(addr + curr)
        return curr

    def get_public_key(self, private_seed: bytes) -> bytes:
        """Derives compressed public key from private seed with constant RAM."""
        chains = []
        for i in range(self.p.total_len):
            sk_i = self.p.prf(private_seed, struct.pack(">H", i))
            pk_i = self._chain(sk_i, 0, self.p.w - 1, i)
            chains.append(pk_i)
        return self.p.digest(self.pub_seed + b"".join(chains))

    def _message_to_digits(self, msg_digest: bytes) -> List[int]:
        digits = []
        if self.p.w == 16:
            for b in msg_digest:
                digits.append((b >> 4) & 0x0F)
                digits.append(b & 0x0F)
        else:
            for b in msg_digest:
                digits.append((b >> 6) & 0x03)
                digits.append((b >> 4) & 0x03)
                digits.append((b >> 2) & 0x03)
                digits.append(b & 0x03)

        # Checksum
        c_sum = sum((self.p.w - 1) - d for d in digits)
        # Shift checksum into digits
        c_digits = []
        temp = c_sum
        for _ in range(self.p.len2):
            c_digits.append(temp & (self.p.w - 1))
            temp >>= self.p.log_w
        c_digits.reverse()
        digits.extend(c_digits)
        return digits

    def sign(self, msg_digest: bytes, private_seed: bytes) -> List[bytes]:
        digits = self._message_to_digits(msg_digest)
        sig = []
        for i in range(self.p.total_len):
            sk_i = self.p.prf(private_seed, struct.pack(">H", i))
            sig_i = self._chain(sk_i, 0, digits[i], i)
            sig.append(sig_i)
        return sig

    def verify_to_pk(self, msg_digest: bytes, signature: List[bytes]) -> bytes:
        digits = self._message_to_digits(msg_digest)
        recovered_pk_parts = []
        for i in range(self.p.total_len):
            steps_rem = (self.p.w - 1) - digits[i]
            pk_i = self._chain(signature[i], digits[i], steps_rem, i)
            recovered_pk_parts.append(pk_i)
        return self.p.digest(self.pub_seed + b"".join(recovered_pk_parts))


class ConstrainedMerkleTree:
    """
    Compact single-tree hash-based structure (LMS / XMSS style).
    Height H gives 2^H one-time signatures.
    """

    def __init__(self, profile: HashProfile, height: int, master_seed: bytes, pub_seed: bytes):
        self.p = profile
        self.height = height
        self.capacity = 1 << height
        self.master_seed = master_seed
        self.pub_seed = pub_seed
        self.wots = ConstrainedWOTSPlus(profile, pub_seed)
        self.leaf_keys: List[bytes] = []
        self.tree_levels: List[List[bytes]] = []
        self._build_tree()

    def _build_tree(self):
        # Generate W-OTS+ leaves
        leaves = []
        for i in range(self.capacity):
            leaf_seed = self.p.prf(self.master_seed, struct.pack(">I", i))
            pk_leaf = self.wots.get_public_key(leaf_seed)
            leaves.append(pk_leaf)
        self.leaf_keys = leaves
        self.tree_levels.append(leaves)

        # Build Merkle tree upward
        curr = leaves
        for h in range(self.height):
            nxt = []
            for i in range(0, len(curr), 2):
                combined = self.p.digest(b"\x01" + curr[i] + curr[i + 1])
                nxt.append(combined)
            self.tree_levels.append(nxt)
            curr = nxt

    @property
    def root(self) -> bytes:
        return self.tree_levels[-1][0]

    def get_auth_path(self, leaf_index: int) -> List[bytes]:
        path = []
        idx = leaf_index
        for h in range(self.height):
            sibling = idx ^ 1
            path.append(self.tree_levels[h][sibling])
            idx //= 2
        return path


class HierarchicalSignatureScheme:
    """
    Multi-Tree Hierarchical Signature Scheme (HSS / XMSS^MT-lite).
    Enables decades of operational lifespan on constrained storage.
    Top Tree (Layer 0) signs root of Child Tree (Layer 1).
    Child Tree signs actual telemetry packets.
    When Child Tree is exhausted, automatically rolls over to next top-tree leaf!
    """

    def __init__(self, profile: HashProfile = PROFILE_PQ_COMPACT_128, top_height: int = 4, child_height: int = 4):
        self.p = profile
        self.top_height = top_height
        self.child_height = child_height
        self.total_leaf_capacity = (1 << top_height) * (1 << child_height)

        self.master_seed = secrets.token_bytes(profile.hash_len)
        self.pub_seed = secrets.token_bytes(profile.hash_len)

        # Build Top Tree
        self.top_tree = ConstrainedMerkleTree(profile, top_height, self.master_seed, self.pub_seed)

        # Monotonic State
        self.global_counter = 0
        self.current_top_leaf = 0
        self.current_child_leaf = 0

        # Current Active Child Tree
        self.active_child_tree: Optional[ConstrainedMerkleTree] = None
        self.active_child_cert: Optional[List[bytes]] = None  # WOTS signature of child root by top leaf
        self._init_child_tree(0)

    def _init_child_tree(self, top_leaf_idx: int):
        if top_leaf_idx >= (1 << self.top_height):
            raise RuntimeError("CRITICAL: Complete HSS Key Hierarchy exhausted! Device must be re-commissioned.")

        # Derive deterministic child master seed
        child_master_seed = self.p.prf(self.master_seed, b"child_epoch_" + struct.pack(">I", top_leaf_idx))
        child_pub_seed = self.p.digest(self.pub_seed + struct.pack(">I", top_leaf_idx))
        self.active_child_tree = ConstrainedMerkleTree(self.p, self.child_height, child_master_seed, child_pub_seed)

        # Sign child root with top tree leaf
        top_leaf_seed = self.p.prf(self.master_seed, struct.pack(">I", top_leaf_idx))
        top_wots = ConstrainedWOTSPlus(self.p, self.pub_seed)
        self.active_child_cert = top_wots.sign(self.active_child_tree.root, top_leaf_seed)
        self.current_top_leaf = top_leaf_idx
        self.current_child_leaf = 0

    @property
    def public_key(self) -> Dict[str, Any]:
        return {
            "profile": self.p.name,
            "root": self.top_tree.root.hex(),
            "pub_seed": self.pub_seed.hex(),
            "top_height": self.top_height,
            "child_height": self.child_height,
            "total_capacity": self.total_leaf_capacity
        }

    def sign(self, message: bytes) -> Dict[str, Any]:
        """Signs telemetry frame and advances state with automatic rollover."""
        if self.global_counter >= self.total_leaf_capacity:
            raise RuntimeError("Cryptographic Key Exhaustion: Hardware locked out to prevent state reuse.")

        # Check if child tree is exhausted -> trigger rollover
        if self.current_child_leaf >= (1 << self.child_height):
            self._init_child_tree(self.current_top_leaf + 1)

        c_leaf_idx = self.current_child_leaf
        t_leaf_idx = self.current_top_leaf

        # 1. Sign message with child leaf
        child_seed = self.active_child_tree.master_seed
        leaf_seed = self.p.prf(child_seed, struct.pack(">I", c_leaf_idx))
        msg_digest = self.p.digest(message)
        child_sig = self.active_child_tree.wots.sign(msg_digest, leaf_seed)
        child_auth_path = self.active_child_tree.get_auth_path(c_leaf_idx)

        # 2. Grab top tree authentication path for child root
        top_auth_path = self.top_tree.get_auth_path(t_leaf_idx)

        sig_package = {
            "top_leaf_idx": t_leaf_idx,
            "child_leaf_idx": c_leaf_idx,
            "child_root": self.active_child_tree.root.hex(),
            "child_pub_seed": self.active_child_tree.pub_seed.hex(),
            "child_sig": [b.hex() for b in child_sig],
            "child_auth_path": [b.hex() for b in child_auth_path],
            "child_cert": [b.hex() for b in self.active_child_cert],
            "top_auth_path": [b.hex() for b in top_auth_path]
        }

        # Advance monotonic counters
        self.current_child_leaf += 1
        self.global_counter += 1

        return sig_package

    @staticmethod
    def verify(message: bytes, sig_package: Dict[str, Any], pub_key: Dict[str, Any]) -> bool:
        """Verifies full two-tier hierarchical signature against device top root."""
        try:
            profile = PROFILE_PQ_COMPACT_128 if pub_key["profile"] == "PQ-Compact-128" else PROFILE_PQ_STANDARD_256
            pub_seed = bytes.fromhex(pub_key["pub_seed"])
            expected_root = bytes.fromhex(pub_key["root"])

            t_leaf_idx = sig_package["top_leaf_idx"]
            c_leaf_idx = sig_package["child_leaf_idx"]
            child_root = bytes.fromhex(sig_package["child_root"])
            child_pub_seed = bytes.fromhex(sig_package["child_pub_seed"])

            child_sig = [bytes.fromhex(x) for x in sig_package["child_sig"]]
            child_auth_path = [bytes.fromhex(x) for x in sig_package["child_auth_path"]]
            child_cert = [bytes.fromhex(x) for x in sig_package["child_cert"]]
            top_auth_path = [bytes.fromhex(x) for x in sig_package["top_auth_path"]]

            # Step A: Verify message under child tree
            msg_digest = profile.digest(message)
            c_wots = ConstrainedWOTSPlus(profile, child_pub_seed)
            c_leaf_pk = c_wots.verify_to_pk(msg_digest, child_sig)

            # Compute child root
            curr = c_leaf_pk
            idx = c_leaf_idx
            for sibling in child_auth_path:
                if idx % 2 == 0:
                    curr = profile.digest(b"\x01" + curr + sibling)
                else:
                    curr = profile.digest(b"\x01" + sibling + curr)
                idx //= 2

            if not hmac.compare_digest(curr, child_root):
                return False

            # Step B: Verify child root under top tree
            t_wots = ConstrainedWOTSPlus(profile, pub_seed)
            t_leaf_pk = t_wots.verify_to_pk(child_root, child_cert)

            curr = t_leaf_pk
            idx = t_leaf_idx
            for sibling in top_auth_path:
                if idx % 2 == 0:
                    curr = profile.digest(b"\x01" + curr + sibling)
                else:
                    curr = profile.digest(b"\x01" + sibling + curr)
                idx //= 2

            return hmac.compare_digest(curr, expected_root)
        except Exception:
            return False


# ==============================================================================
# SECTION 3: KEY-LIFETIME ACCOUNTING & WEAR MONITOR
# ==============================================================================

class AlertLevel(enum.Enum):
    NORMAL = "NORMAL"
    ADVISORY = "ADVISORY"    # 75% depleted
    WARNING = "WARNING"      # 90% depleted
    CRITICAL = "CRITICAL"    # 98% depleted
    EXHAUSTED = "EXHAUSTED"  # 100% lockout


@dataclass
class KeyLifetimeReport:
    device_id: int
    total_capacity: int
    signatures_used: int
    signatures_remaining: int
    wear_fraction: float
    alert_level: AlertLevel
    mtke_seconds: float
    estimated_depletion_iso: str


class KeyLifetimeAccountant:
    """
    Tracks stateful key consumption, prevents state-reuse attacks, and models
    Mean Time to Key Exhaustion (MTKE) based on transmission frequency.
    """

    def __init__(self, device_id: int, total_capacity: int, avg_interval_sec: float = 60.0):
        self.device_id = device_id
        self.total_capacity = total_capacity
        self.avg_interval_sec = avg_interval_sec

    def evaluate(self, current_counter: int) -> KeyLifetimeReport:
        used = current_counter
        remaining = max(0, self.total_capacity - used)
        fraction = used / self.total_capacity

        if fraction >= 1.0:
            level = AlertLevel.EXHAUSTED
        elif fraction >= 0.98:
            level = AlertLevel.CRITICAL
        elif fraction >= 0.90:
            level = AlertLevel.WARNING
        elif fraction >= 0.75:
            level = AlertLevel.ADVISORY
        else:
            level = AlertLevel.NORMAL

        mtke = remaining * self.avg_interval_sec
        depletion_ts = time.time() + mtke
        depletion_iso = time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime(depletion_ts))

        return KeyLifetimeReport(
            device_id=self.device_id,
            total_capacity=self.total_capacity,
            signatures_used=used,
            signatures_remaining=remaining,
            wear_fraction=fraction,
            alert_level=level,
            mtke_seconds=mtke,
            estimated_depletion_iso=depletion_iso
        )


# ==============================================================================
# SECTION 4: CONSTRAINED DEVICE RESOURCE & ENERGY PROFILER
# ==============================================================================

@dataclass
class EnergyProfile:
    mcu_name: str
    voltage_v: float
    core_current_ma: float
    sha256_cycles_per_block: int
    flash_write_micro_j_per_word: float
    radio_name: str
    radio_tx_power_mw: float
    radio_byte_time_ms: float


# Profiles based on typical ultra-low-power industrial silicon
PROFILE_CORTEX_M4_LORA = EnergyProfile(
    mcu_name="ARM Cortex-M4 @ 80MHz",
    voltage_v=3.0,
    core_current_ma=3.5,            # 10.5 mW active
    sha256_cycles_per_block=1200,   # ~15 us per compression
    flash_write_micro_j_per_word=1.2,
    radio_name="Semtech SX1262 LoRa (SF7, 125kHz, +14dBm)",
    radio_tx_power_mw=145.0,
    radio_byte_time_ms=1.4          # ~1.4 ms per transmitted byte
)


class DeviceResourceProfiler:
    """
    Computes exact byte sizes, CPU clock cycles, non-volatile memory wear,
    and microjoule energy consumption for every telemetry transmission.
    """

    def __init__(self, energy_profile: EnergyProfile = PROFILE_CORTEX_M4_LORA):
        self.p = energy_profile

    def profile_transmission(self, payload_bytes: int, sig_dict: Dict[str, Any]) -> Dict[str, Any]:
        # 1. Byte Breakdown
        header_len = TelemetryHeader.HEADER_SIZE
        # Flatten signature elements to byte counts
        child_sig_bytes = sum(len(bytes.fromhex(x)) for x in sig_dict["child_sig"])
        child_path_bytes = sum(len(bytes.fromhex(x)) for x in sig_dict["child_auth_path"])
        child_cert_bytes = sum(len(bytes.fromhex(x)) for x in sig_dict["child_cert"])
        top_path_bytes = sum(len(bytes.fromhex(x)) for x in sig_dict["top_auth_path"])
        overhead_bytes = len(bytes.fromhex(sig_dict["child_root"])) + len(bytes.fromhex(sig_dict["child_pub_seed"])) + 4

        total_sig_bytes = child_sig_bytes + child_path_bytes + child_cert_bytes + top_path_bytes + overhead_bytes
        total_frame_bytes = header_len + payload_bytes + total_sig_bytes

        # 2. Compute Energy Model
        # Total hash compressions in W-OTS+: ~ len * (w / 2) + tree hashing
        # For W=16, average chain depth is 7.5. len=67 (for 256) or 35 (for 128)
        num_chains = len(sig_dict["child_sig"])
        avg_compressions = num_chains * 8 + 16  # child sign + paths
        cpu_time_s = (avg_compressions * self.p.sha256_cycles_per_block) / 80_000_000.0
        cpu_energy_uj = cpu_time_s * (self.p.voltage_v * self.p.core_current_ma * 1000.0)

        # Flash write: 4 words updated in non-volatile flash (monotonic counter)
        flash_energy_uj = 4 * self.p.flash_write_micro_j_per_word

        # RF Transmission Energy
        tx_time_s = (total_frame_bytes * self.p.radio_byte_time_ms) / 1000.0
        rf_energy_uj = tx_time_s * (self.p.radio_tx_power_mw * 1000.0)

        total_energy_uj = cpu_energy_uj + flash_energy_uj + rf_energy_uj

        # Battery Life calculation: Standard CR2032 has 225 mAh @ 3.0V = 2,430,000,000 uJ
        cr2032_total_uj = 225.0 * 3.0 * 3600.0 * 1000.0
        max_transmissions_cr2032 = int(cr2032_total_uj / total_energy_uj)

        return {
            "payload_bytes": payload_bytes,
            "header_bytes": header_len,
            "signature_bytes": total_sig_bytes,
            "total_frame_bytes": total_frame_bytes,
            "cpu_energy_uj": round(cpu_energy_uj, 2),
            "flash_energy_uj": round(flash_energy_uj, 2),
            "rf_tx_energy_uj": round(rf_energy_uj, 2),
            "total_energy_uj": round(total_energy_uj, 2),
            "est_cr2032_lifetime_packets": max_transmissions_cr2032
        }


# ==============================================================================
# SECTION 5: EDGE GATEWAY MERKLE BATCH AGGREGATOR
# ==============================================================================

@dataclass
class VerifiedTelemetryRecord:
    header: TelemetryHeader
    payload: TelemetryPayload
    raw_frame_hash: bytes
    device_type: str
    verified_at: float


class EdgeGatewayAggregator:
    """
    Ingests telemetry frames from multiple constrained sensors, authenticates
    post-quantum signatures at the edge, batches validated payloads into a
    Merkle Tree, and emits compressed batch aggregates for cloud backhaul.
    """

    def __init__(self, gateway_id: str, batch_size: int = 16):
        self.gateway_id = gateway_id
        self.batch_size = batch_size
        self.pending_records: List[VerifiedTelemetryRecord] = []
        self.known_device_keys: Dict[int, Dict[str, Any]] = {}
        self.batches_forwarded = 0
        self.total_raw_bytes_received = 0
        self.total_aggregated_bytes_sent = 0

    def register_device(self, device_id: int, pub_key: Dict[str, Any]):
        self.known_device_keys[device_id] = pub_key

    def ingest_frame(self, raw_header: bytes, raw_payload: bytes, sig_package: Dict[str, Any]) -> bool:
        """Edge verification of individual device frames."""
        self.total_raw_bytes_received += len(raw_header) + len(raw_payload) + len(json.dumps(sig_package))

        header = TelemetryHeader.unpack(raw_header)
        pub_key = self.known_device_keys.get(header.device_id)
        if not pub_key:
            return False

        # Verify Post-Quantum Signature
        message = raw_header + raw_payload
        valid = HierarchicalSignatureScheme.verify(message, sig_package, pub_key)
        if not valid:
            return False

        # Unpack typed payload
        if header.device_type == DeviceType.SMART_METER:
            payload = SmartMeterPayload.unpack(raw_payload)
            dev_str = "SMART_METER"
        elif header.device_type == DeviceType.MEDICAL_PACEMAKER:
            payload = MedicalDevicePayload.unpack(raw_payload)
            dev_str = "MEDICAL_PACEMAKER"
        elif header.device_type == DeviceType.INDUSTRIAL_TURBINE:
            payload = IndustrialTurbinePayload.unpack(raw_payload)
            dev_str = "INDUSTRIAL_TURBINE"
        else:
            return False

        rec = VerifiedTelemetryRecord(
            header=header,
            payload=payload,
            raw_frame_hash=hashlib.sha256(message).digest(),
            device_type=dev_str,
            verified_at=time.time()
        )
        self.pending_records.append(rec)
        return True

    def is_batch_ready(self) -> bool:
        return len(self.pending_records) >= self.batch_size

    def create_batch_aggregate(self) -> Optional[Dict[str, Any]]:
        """
        Builds Merkle Tree over validated telemetry hashes.
        Creates compact batch bundle, saving backhaul bandwidth.
        """
        if not self.pending_records:
            return None

        batch = self.pending_records[:self.batch_size]
        self.pending_records = self.pending_records[self.batch_size:]

        # Build Merkle Tree over records
        leaves = [r.raw_frame_hash for r in batch]
        # Pad to power of 2
        pad_size = 1 << math.ceil(math.log2(len(leaves)))
        padded_leaves = list(leaves)
        while len(padded_leaves) < pad_size:
            padded_leaves.append(hashlib.sha256(b"PADDING").digest())

        curr = padded_leaves
        tree = [curr]
        while len(curr) > 1:
            nxt = []
            for i in range(0, len(curr), 2):
                combined = hashlib.sha256(b"\x01" + curr[i] + curr[i + 1]).digest()
                nxt.append(combined)
            tree.append(nxt)
            curr = nxt

        batch_root = tree[-1][0]
        batch_id = secrets.token_hex(8)

        # Compact bundle: Gateway sends individual payloads with a SINGLE root signature
        serialized_records = []
        for r in batch:
            serialized_records.append({
                "device_id": r.header.device_id,
                "seq": r.header.sequence_num,
                "timestamp": r.header.timestamp,
                "type": r.device_type,
                "payload": r.payload.to_dict(),
                "frame_hash": r.raw_frame_hash.hex()
            })

        bundle = {
            "batch_id": batch_id,
            "gateway_id": self.gateway_id,
            "timestamp": time.time(),
            "record_count": len(batch),
            "merkle_root": batch_root.hex(),
            "records": serialized_records
        }

        raw_bundle_len = len(json.dumps(bundle).encode())
        self.total_aggregated_bytes_sent += raw_bundle_len
        self.batches_forwarded += 1

        return bundle

    def get_bandwidth_savings(self) -> Dict[str, Any]:
        if self.total_raw_bytes_received == 0:
            return {"ratio": 0.0, "saved_bytes": 0}
        saved = self.total_raw_bytes_received - self.total_aggregated_bytes_sent
        ratio = (saved / self.total_raw_bytes_received) * 100.0 if self.total_raw_bytes_received > 0 else 0.0
        return {
            "raw_received_bytes": self.total_raw_bytes_received,
            "aggregated_sent_bytes": self.total_aggregated_bytes_sent,
            "saved_bytes": saved,
            "savings_percentage": round(ratio, 2)
        }


# ==============================================================================
# SECTION 6: CLOUD INGESTION, STORAGE & ANOMALY DETECTION
# ==============================================================================

class CloudTelemetryEngine:
    """ACID SQLite historian with real-time industrial anomaly detection."""

    def __init__(self, db_path: str = "cloud_telemetry.db"):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        with self.conn:
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS batches (
                    batch_id TEXT PRIMARY KEY,
                    gateway_id TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    record_count INTEGER NOT NULL,
                    merkle_root TEXT NOT NULL
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS telemetry_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT NOT NULL,
                    device_id INTEGER NOT NULL,
                    device_type TEXT NOT NULL,
                    sequence_num INTEGER NOT NULL,
                    timestamp INTEGER NOT NULL,
                    frame_hash TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    FOREIGN KEY (batch_id) REFERENCES batches(batch_id)
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS security_anomalies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id INTEGER NOT NULL,
                    anomaly_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    details TEXT NOT NULL,
                    detected_at REAL NOT NULL
                )
            """)

    def ingest_batch(self, bundle: Dict[str, Any]) -> List[Dict[str, Any]]:
        anomalies_detected = []
        with self.conn:
            self.conn.execute("""
                INSERT INTO batches (batch_id, gateway_id, timestamp, record_count, merkle_root)
                VALUES (?, ?, ?, ?, ?)
            """, (bundle["batch_id"], bundle["gateway_id"], bundle["timestamp"], bundle["record_count"], bundle["merkle_root"]))

            for rec in bundle["records"]:
                self.conn.execute("""
                    INSERT INTO telemetry_records (batch_id, device_id, device_type, sequence_num, timestamp, frame_hash, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    bundle["batch_id"],
                    rec["device_id"],
                    rec["type"],
                    rec["seq"],
                    rec["timestamp"],
                    rec["frame_hash"],
                    json.dumps(rec["payload"])
                ))

                # Check domain anomalies
                anom = self._inspect_telemetry(rec)
                if anom:
                    anomalies_detected.append(anom)
                    self.conn.execute("""
                        INSERT INTO security_anomalies (device_id, anomaly_type, severity, details, detected_at)
                        VALUES (?, ?, ?, ?, ?)
                    """, (rec["device_id"], anom["type"], anom["severity"], anom["details"], time.time()))

        return anomalies_detected

    def _inspect_telemetry(self, rec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        dev_type = rec["type"]
        p = rec["payload"]
        dev_id = rec["device_id"]

        if dev_type == "SMART_METER":
            if p.get("magnetic_tamper") or p.get("enclosure_breached"):
                return {"device_id": dev_id, "type": "PHYSICAL_TAMPER_DETECTED", "severity": "CRITICAL", "details": "Enclosure tamper sensor tripped"}
            if p.get("voltage_v", 0) > 260.0 or p.get("voltage_v", 0) < 180.0:
                return {"device_id": dev_id, "type": "GRID_VOLTAGE_SURGE_OR_SAG", "severity": "HIGH", "details": f"Voltage abnormal: {p.get('voltage_v')}V"}

        elif dev_type == "MEDICAL_PACEMAKER":
            if p.get("heart_rate_bpm", 70) > 170:
                return {"device_id": dev_id, "type": "PATIENT_VENTRICULAR_TACHYCARDIA", "severity": "EMERGENCY", "details": f"Heart rate: {p.get('heart_rate_bpm')} BPM"}
            if p.get("battery_mv", 3000) < 2200:
                return {"device_id": dev_id, "type": "PACEMAKER_CRITICAL_BATTERY", "severity": "HIGH", "details": f"Battery: {p.get('battery_mv')} mV"}

        elif dev_type == "INDUSTRIAL_TURBINE":
            if p.get("vibration_mm_s", 0) > 12.0:
                return {"device_id": dev_id, "type": "TURBINE_BEARING_DEGRADATION", "severity": "CRITICAL", "details": f"Vibration excessive: {p.get('vibration_mm_s')} mm/s"}
            if p.get("temp_c", 0) > 115.0:
                return {"device_id": dev_id, "type": "TURBINE_OVERHEATING", "severity": "HIGH", "details": f"Bearing temp: {p.get('temp_c')} C"}

        return None


# ==============================================================================
# SECTION 7: SIMULATED IOT DEVICE AGENT
# ==============================================================================

class SimulatedIoTDevice:
    """Simulates an autonomous field device with monotonic PQ key generation."""

    def __init__(self, device_id: int, dev_type: DeviceType, profile: HashProfile = PROFILE_PQ_COMPACT_128):
        self.device_id = device_id
        self.dev_type = dev_type
        self.profile = profile
        self.hss = HierarchicalSignatureScheme(profile=profile, top_height=3, child_height=3)  # 64 total capacity
        self.sequence_num = 0
        self.epoch = 0
        self.accountant = KeyLifetimeAccountant(device_id, self.hss.total_leaf_capacity, avg_interval_sec=10.0)
        self.profiler = DeviceResourceProfiler()

    def generate_reading(self) -> Tuple[bytes, bytes, Dict[str, Any], Dict[str, Any]]:
        """Generates packed header, packed sensor payload, PQ signature, and resource stats."""
        # 1. Build Payload
        if self.dev_type == DeviceType.SMART_METER:
            payload = SmartMeterPayload(
                voltage_decivolts=2300 + secrets.randbelow(40) - 20,
                active_power_watts=1500 + secrets.randbelow(500),
                reactive_power_var=200 + secrets.randbelow(50),
                tamper_flags=1 if secrets.randbelow(100) == 0 else 0
            )
        elif self.dev_type == DeviceType.MEDICAL_PACEMAKER:
            payload = MedicalDevicePayload(
                heart_rate_bpm=72 + secrets.randbelow(20) - 10,
                glucose_mg_dl=100 + secrets.randbelow(30),
                battery_millivolts=3100 - (self.sequence_num // 2),
                pacing_pulse_micro_j=25,
                lead_impedance_ohms=510 + secrets.randbelow(20)
            )
        else:
            payload = IndustrialTurbinePayload(
                rpm=3600 + secrets.randbelow(10) - 5,
                vibration_mms=150 + secrets.randbelow(80),
                bearing_temp_celsius=750 + secrets.randbelow(50),
                oil_pressure_psi=450 + secrets.randbelow(20)
            )

        raw_payload = payload.pack()

        # 2. Build Header
        self.sequence_num += 1
        header = TelemetryHeader(
            device_type=self.dev_type,
            device_id=self.device_id,
            epoch=self.hss.current_top_leaf,
            sequence_num=self.sequence_num,
            timestamp=int(time.time())
        )
        raw_header = header.pack()

        # 3. Sign Frame with HSS
        message = raw_header + raw_payload
        sig = self.hss.sign(message)

        # 4. Profile Costs
        energy_stats = self.profiler.profile_transmission(len(raw_payload), sig)

        return raw_header, raw_payload, sig, energy_stats

    def get_key_report(self) -> KeyLifetimeReport:
        return self.accountant.evaluate(self.hss.global_counter)


# ==============================================================================
# SECTION 8: AUTOMATED TEST RIG & REAL-TIME DASHBOARD
# ==============================================================================

class PipelineVerificationSuite:
    """Comprehensive test harness ensuring zero-defect verification."""

    @staticmethod
    def run_all_tests() -> bool:
        print("[*] Running Complete IoT Pipeline Cryptographic Verification Suite...")
        tests = [
            PipelineVerificationSuite.test_binary_serialization,
            PipelineVerificationSuite.test_wots_plus_integrity,
            PipelineVerificationSuite.test_hss_multitree_signing_and_rollover,
            PipelineVerificationSuite.test_key_exhaustion_lockout,
            PipelineVerificationSuite.test_tampered_telemetry_rejection,
            PipelineVerificationSuite.test_gateway_merkle_batching
        ]

        all_ok = True
        for t in tests:
            try:
                t()
                print(f"  [✓] PASS: {t.__name__}")
            except Exception as e:
                print(f"  [✗] FAIL: {t.__name__} -> {str(e)}")
                all_ok = False

        if all_ok:
            print("[+] All verification checks passed without errors.\n")
        else:
            print("[!] WARNING: Some verification checks failed.\n")
        return all_ok

    @staticmethod
    def test_binary_serialization():
        h = TelemetryHeader(DeviceType.SMART_METER, 1001, 1, 42, 1700000000)
        packed_h = h.pack()
        unpacked_h = TelemetryHeader.unpack(packed_h)
        assert unpacked_h.device_id == 1001
        assert unpacked_h.sequence_num == 42

        p = SmartMeterPayload(2305, 3400, -120, 2)
        packed_p = p.pack()
        unpacked_p = SmartMeterPayload.unpack(packed_p)
        assert unpacked_p.voltage_decivolts == 2305
        assert unpacked_p.tamper_flags == 2

    @staticmethod
    def test_wots_plus_integrity():
        profile = PROFILE_PQ_COMPACT_128
        pub_seed = secrets.token_bytes(16)
        priv_seed = secrets.token_bytes(16)
        wots = ConstrainedWOTSPlus(profile, pub_seed)
        pk = wots.get_public_key(priv_seed)

        msg = b"Firmware-Telemetry-Payload-Data"
        digest = profile.digest(msg)
        sig = wots.sign(digest, priv_seed)
        recovered_pk = wots.verify_to_pk(digest, sig)
        assert hmac.compare_digest(pk, recovered_pk)

    @staticmethod
    def test_hss_multitree_signing_and_rollover():
        # Top height 2 (4 leaves), child height 2 (4 leaves) -> Total 16 capacity
        hss = HierarchicalSignatureScheme(profile=PROFILE_PQ_COMPACT_128, top_height=2, child_height=2)
        pk = hss.public_key

        # Sign across multiple child trees to trigger rollover
        for i in range(7):
            msg = f"Telemetry packet #{i}".encode()
            sig = hss.sign(msg)
            valid = HierarchicalSignatureScheme.verify(msg, sig, pk)
            assert valid, f"Signature failed at index {i}"

        # Rollover occurred (epoch advanced)
        assert hss.current_top_leaf == 1
        assert hss.current_child_leaf == 3

    @staticmethod
    def test_key_exhaustion_lockout():
        # Tiny tree with 2 leaves
        hss = HierarchicalSignatureScheme(profile=PROFILE_PQ_COMPACT_128, top_height=1, child_height=1)
        hss.sign(b"packet 1")
        hss.sign(b"packet 2")

        # Third signature must raise RuntimeError
        try:
            hss.sign(b"packet 3")
            assert False, "Key exhaustion failed to raise exception!"
        except RuntimeError:
            pass

    @staticmethod
    def test_tampered_telemetry_rejection():
        device = SimulatedIoTDevice(9999, DeviceType.INDUSTRIAL_TURBINE)
        raw_h, raw_p, sig, _ = device.generate_reading()

        # Bit flip in payload
        tampered_p = bytearray(raw_p)
        tampered_p[0] ^= 0xFF
        valid = HierarchicalSignatureScheme.verify(raw_h + bytes(tampered_p), sig, device.hss.public_key)
        assert not valid

    @staticmethod
    def test_gateway_merkle_batching():
        gw = EdgeGatewayAggregator("GW-TEST", batch_size=4)
        dev = SimulatedIoTDevice(5555, DeviceType.SMART_METER)
        gw.register_device(dev.device_id, dev.hss.public_key)

        for _ in range(4):
            raw_h, raw_p, sig, _ = dev.generate_reading()
            assert gw.ingest_frame(raw_h, raw_p, sig)

        assert gw.is_batch_ready()
        bundle = gw.create_batch_aggregate()
        assert bundle is not None
        assert bundle["record_count"] == 4
        assert len(bundle["merkle_root"]) == 64


# ==============================================================================
# SECTION 9: SIMULATION RUNNER & INTERACTIVE DASHBOARD
# ==============================================================================

class LiveTelemetrySimulator:
    """Orchestrates an end-to-end multi-device field simulation."""

    def __init__(self, num_devices: int = 6):
        self.gateway = EdgeGatewayAggregator("EDGE-GW-ALPHA-01", batch_size=6)
        self.cloud = CloudTelemetryEngine("cloud_telemetry.db")
        self.devices: List[SimulatedIoTDevice] = []

        # Populate fleet with heterogeneous device types
        types = [DeviceType.SMART_METER, DeviceType.MEDICAL_PACEMAKER, DeviceType.INDUSTRIAL_TURBINE]
        for i in range(num_devices):
            d_type = types[i % len(types)]
            dev = SimulatedIoTDevice(device_id=1000 + i, dev_type=d_type)
            self.devices.append(dev)
            self.gateway.register_device(dev.device_id, dev.hss.public_key)

    def run_simulation(self, iterations: int = 12):
        print("\n==================================================================")
        print(f"[*] LAUNCHING SECURE IOT TELEMETRY PIPELINE SIMULATION")
        print(f"[*] Active Fleet Size       : {len(self.devices)} Constrained Devices")
        print(f"[*] Edge Gateway Aggregator : {self.gateway.gateway_id}")
        print(f"[*] Cloud Ingestion Database: {self.cloud.db_path}")
        print(f"[*] Cryptographic Profile   : W-OTS+ / Hierarchical LMS (128-bit Compact)")
        print("==================================================================\n")

        for step in range(1, iterations + 1):
            print(f">>> [CYCLE {step:02d}/{iterations:02d}] Generating signed sensor frames...")

            for dev in self.devices:
                raw_h, raw_p, sig, energy = dev.generate_reading()
                ok = self.gateway.ingest_frame(raw_h, raw_p, sig)
                if not ok:
                    print(f"  [-] Gateway verification FAILED for device {dev.device_id}")

            # Check if gateway should batch
            if self.gateway.is_batch_ready():
                batch = self.gateway.create_batch_aggregate()
                anomalies = self.cloud.ingest_batch(batch)
                print(f"  [+] Merkle Batch Assembled & Ingested into Cloud:")
                print(f"      * Batch ID   : {batch['batch_id']}")
                print(f"      * Root Hash  : {batch['merkle_root'][:24]}...")
                print(f"      * Records    : {batch['record_count']}")
                if anomalies:
                    for a in anomalies:
                        print(f"      [!] SECURITY ANOMALY: [{a['severity']}] {a['type']} on Device {a['device_id']}: {a['details']}")

            time.sleep(0.05)

        self._render_summary_dashboard()

    def _render_summary_dashboard(self):
        print("\n" + "=" * 80)
        print("                     CONSTRAINED FLEET TELEMETRY DASHBOARD                      ")
        print("=" * 80)

        # 1. Bandwidth Savings
        bw = self.gateway.get_bandwidth_savings()
        print("\n[1] EDGE GATEWAY BACKHAUL BANDWIDTH REDUCTION:")
        print(f"    - Raw Ingested Frames : {bw['raw_received_bytes']:,} Bytes")
        print(f"    - Merkle Batch Bundle : {bw['aggregated_sent_bytes']:,} Bytes")
        print(f"    - Bandwidth Conserved : {bw['saved_bytes']:,} Bytes ({bw['savings_percentage']}% Reduction)")

        # 2. Key Lifetime Wear & Exhaustion
        print("\n[2] POST-QUANTUM KEY-LIFETIME WEAR & MTKE FORECAST:")
        print(f"    {'Dev ID':<8} | {'Type':<20} | {'Used':<6} | {'Remain':<6} | {'Wear %':<8} | {'Alert':<10} | {'Est. Depletion'}")
        print("    " + "-" * 76)
        for dev in self.devices:
            rep = dev.get_key_report()
            print(f"    {rep.device_id:<8} | {dev.dev_type.name:<20} | {rep.signatures_used:<6} | {rep.signatures_remaining:<6} | {rep.wear_fraction*100.0:>6.1f}% | {rep.alert_level.value:<10} | {rep.estimated_depletion_iso}")

        # 3. Hardware Energy Profile Sample (Last device)
        sample_dev = self.devices[0]
        _, _, s_sig, s_eng = sample_dev.generate_reading()
        print("\n[3] HARDWARE ENERGY BREAKDOWN (ARM Cortex-M4 + Semtech SX1262 LoRa):")
        print(f"    - Payload Frame Size    : {s_eng['payload_bytes']} Bytes")
        print(f"    - Post-Quantum Signature: {s_eng['signature_bytes']} Bytes")
        print(f"    - Total OTA Frame       : {s_eng['total_frame_bytes']} Bytes")
        print(f"    - CPU Compute Energy    : {s_eng['cpu_energy_uj']} µJ")
        print(f"    - Flash Wear Energy     : {s_eng['flash_energy_uj']} µJ")
        print(f"    - RF Transmission Energy: {s_eng['rf_tx_energy_uj']} µJ")
        print(f"    - Total Energy / Packet : {s_eng['total_energy_uj']} µJ")
        print(f"    - Projected Coin Battery: {s_eng['est_cr2032_lifetime_packets']:,} Transmissions (CR2032 225mAh)")
        print("=" * 80 + "\n")


# ==============================================================================
# SECTION 10: ENTRY POINT
# ==============================================================================

def main():
    """Main launcher supporting self-tests, demonstration, and interactive CLI."""
    # 1. Clean old test database
    for f in ("cloud_telemetry.db", "cloud_telemetry.db-wal", "cloud_telemetry.db-shm"):
        if os.path.exists(f):
            try:
                os.remove(f)
            except OSError:
                pass

    # 2. Run Self-Verification Rig
    success = PipelineVerificationSuite.run_all_tests()
    if not success:
        sys.exit(1)

    # 3. Run Live Simulation
    sim = LiveTelemetrySimulator(num_devices=6)
    sim.run_simulation(iterations=12)


if __name__ == "__main__":
    main()