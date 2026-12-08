

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime
import enum
import json
import math
import os
import random
import re
import statistics
import sys
from typing import (
    Any,
    Callable,
    Dict,
    Final,
    List,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)

# ==============================================================================
# SECTION 1: SYSTEM CONSTANTS, ENUMERATIONS & COMPLIANCE DEFINITIONS
# ==============================================================================

CURRENT_YEAR: Final[int] = datetime.datetime.now().year

class RiskTier(str, enum.Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    SAFE = "SAFE"

class AlgorithmFamily(str, enum.Enum):
    RSA = "RSA"
    ECC = "ECC"
    DSA = "DSA"
    DIFFIE_HELLMAN = "DIFFIE_HELLMAN"
    AES = "AES"
    TRIPLE_DES = "3DES"
    SHA1 = "SHA-1"
    SHA2 = "SHA-2"
    SHA3 = "SHA-3"
    ML_KEM = "ML-KEM"
    ML_DSA = "ML-DSA"
    SLH_DSA = "SLH-DSA"
    LMS_XMSS = "LMS/XMSS"
    HYBRID = "HYBRID"
    OTHER = "OTHER"

class QuantumThreatType(str, enum.Enum):
    SHOR_COMPLETE_BREAK = "SHOR_COMPLETE_BREAK"          # Asymmetric keys broken
    GROVER_KEY_HALVING = "GROVER_KEY_HALVING"            # Symmetric strength halved
    COLLISION_DEGRADATION = "COLLISION_DEGRADATION"      # Quantum collision search
    QUANTUM_RESISTANT = "QUANTUM_RESISTANT"              # Post-Quantum secure

class DataSensitivity(str, enum.Enum):
    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"
    RESTRICTED = "RESTRICTED"
    CRITICAL_INFRASTRUCTURE = "CRITICAL_INFRASTRUCTURE"
    TOP_SECRET = "TOP_SECRET"

class SystemLayer(str, enum.Enum):
    HARDWARE_HSM = "HARDWARE_HSM"
    FIRMWARE_BIOS = "FIRMWARE_BIOS"
    OPERATING_SYSTEM = "OPERATING_SYSTEM"
    NETWORK_TLS = "NETWORK_TLS"
    MIDDLEWARE = "MIDDLEWARE"
    APPLICATION = "APPLICATION"
    DATABASE_TDE = "DATABASE_TDE"
    PKI_IDENTITY = "PKI_IDENTITY"

class CNSACategory(str, enum.Enum):
    SOFTWARE_FIRMWARE = "SOFTWARE_FIRMWARE"
    NETWORK_EQUIPMENT = "NETWORK_EQUIPMENT"
    OPERATING_SYSTEMS = "OPERATING_SYSTEMS"
    WEB_TLS_CLOUDSERVICES = "WEB_TLS_CLOUDSERVICES"
    CUSTOM_APPLICATIONS = "CUSTOM_APPLICATIONS"
    LEGACY_SYSTEMS = "LEGACY_SYSTEMS"

# CNSA 2.0 Official Milestones: (Transition Begins, Mandated Completion)
CNSA_MILESTONES: Final[Dict[CNSACategory, Tuple[int, int]]] = {
    CNSACategory.SOFTWARE_FIRMWARE: (2025, 2030),
    CNSACategory.NETWORK_EQUIPMENT: (2026, 2030),
    CNSACategory.OPERATING_SYSTEMS: (2025, 2032),
    CNSACategory.WEB_TLS_CLOUDSERVICES: (2025, 2033),
    CNSACategory.CUSTOM_APPLICATIONS: (2025, 2033),
    CNSACategory.LEGACY_SYSTEMS: (2025, 2035),
}

# Cryptographic Algorithm Break Profile Database
CRYPTO_KNOWLEDGE_BASE: Final[Dict[str, Dict[str, Any]]] = {
    "RSA-1024": {
        "family": AlgorithmFamily.RSA,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 80,
        "effective_quantum_security": 0,
        "replacement": "ML-KEM-768 or ML-DSA-65",
        "nist_standard": "FIPS 203 / FIPS 204",
        "urgency_weight": 1.0,
    },
    "RSA-2048": {
        "family": AlgorithmFamily.RSA,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 112,
        "effective_quantum_security": 0,
        "replacement": "ML-KEM-768 or ML-DSA-65",
        "nist_standard": "FIPS 203 / FIPS 204",
        "urgency_weight": 0.95,
    },
    "RSA-3072": {
        "family": AlgorithmFamily.RSA,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 128,
        "effective_quantum_security": 0,
        "replacement": "ML-KEM-1024 or ML-DSA-87",
        "nist_standard": "FIPS 203 / FIPS 204",
        "urgency_weight": 0.90,
    },
    "RSA-4096": {
        "family": AlgorithmFamily.RSA,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 152,
        "effective_quantum_security": 0,
        "replacement": "ML-KEM-1024 or ML-DSA-87",
        "nist_standard": "FIPS 203 / FIPS 204",
        "urgency_weight": 0.85,
    },
    "ECDSA-P256": {
        "family": AlgorithmFamily.ECC,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 128,
        "effective_quantum_security": 0,
        "replacement": "ML-DSA-65 or SLH-DSA-128",
        "nist_standard": "FIPS 204 / FIPS 205",
        "urgency_weight": 0.95,
    },
    "ECDSA-P384": {
        "family": AlgorithmFamily.ECC,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 192,
        "effective_quantum_security": 0,
        "replacement": "ML-DSA-87 or SLH-DSA-192",
        "nist_standard": "FIPS 204 / FIPS 205",
        "urgency_weight": 0.90,
    },
    "ECDH-P256": {
        "family": AlgorithmFamily.ECC,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 128,
        "effective_quantum_security": 0,
        "replacement": "ML-KEM-768 or X25519+ML-KEM-768",
        "nist_standard": "FIPS 203 Hybrid",
        "urgency_weight": 0.95,
    },
    "ECDH-P384": {
        "family": AlgorithmFamily.ECC,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 192,
        "effective_quantum_security": 0,
        "replacement": "ML-KEM-1024 or X448+ML-KEM-1024",
        "nist_standard": "FIPS 203 Hybrid",
        "urgency_weight": 0.90,
    },
    "ED25519": {
        "family": AlgorithmFamily.ECC,
        "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
        "effective_classical_security": 128,
        "effective_quantum_security": 0,
        "replacement": "ML-DSA-65",
        "nist_standard": "FIPS 204",
        "urgency_weight": 0.95,
    },
    "AES-128": {
        "family": AlgorithmFamily.AES,
        "threat": QuantumThreatType.GROVER_KEY_HALVING,
        "effective_classical_security": 128,
        "effective_quantum_security": 64,
        "replacement": "AES-256",
        "nist_standard": "NIST SP 800-57 Rev 5",
        "urgency_weight": 0.60,
    },
    "AES-192": {
        "family": AlgorithmFamily.AES,
        "threat": QuantumThreatType.GROVER_KEY_HALVING,
        "effective_classical_security": 192,
        "effective_quantum_security": 96,
        "replacement": "AES-256",
        "nist_standard": "NIST SP 800-57 Rev 5",
        "urgency_weight": 0.40,
    },
    "AES-256": {
        "family": AlgorithmFamily.AES,
        "threat": QuantumThreatType.GROVER_KEY_HALVING,
        "effective_classical_security": 256,
        "effective_quantum_security": 128,
        "replacement": "None Required (CNSA 2.0 Compliant)",
        "nist_standard": "CNSA 2.0 Approved",
        "urgency_weight": 0.10,
    },
    "3DES": {
        "family": AlgorithmFamily.TRIPLE_DES,
        "threat": QuantumThreatType.GROVER_KEY_HALVING,
        "effective_classical_security": 80,
        "effective_quantum_security": 40,
        "replacement": "AES-256",
        "nist_standard": "Disallowed (NIST SP 800-131A)",
        "urgency_weight": 1.0,
    },
    "SHA-1": {
        "family": AlgorithmFamily.SHA1,
        "threat": QuantumThreatType.COLLISION_DEGRADATION,
        "effective_classical_security": 60,
        "effective_quantum_security": 30,
        "replacement": "SHA-384 / SHA-512 / SHA3-384",
        "nist_standard": "Disallowed (NIST SP 800-131A)",
        "urgency_weight": 1.0,
    },
    "SHA-256": {
        "family": AlgorithmFamily.SHA2,
        "threat": QuantumThreatType.COLLISION_DEGRADATION,
        "effective_classical_security": 256,
        "effective_quantum_security": 128,
        "replacement": "SHA-384 (CNSA 2.0 preference)",
        "nist_standard": "Acceptable for legacy, Upgrade recommended",
        "urgency_weight": 0.25,
    },
    "SHA-384": {
        "family": AlgorithmFamily.SHA2,
        "threat": QuantumThreatType.QUANTUM_RESISTANT,
        "effective_classical_security": 384,
        "effective_quantum_security": 192,
        "replacement": "None Required (CNSA 2.0 Compliant)",
        "nist_standard": "CNSA 2.0 Approved",
        "urgency_weight": 0.05,
    },
    "ML-KEM-768": {
        "family": AlgorithmFamily.ML_KEM,
        "threat": QuantumThreatType.QUANTUM_RESISTANT,
        "effective_classical_security": 192,
        "effective_quantum_security": 192,
        "replacement": "Current NIST Standard",
        "nist_standard": "FIPS 203",
        "urgency_weight": 0.0,
    },
    "ML-DSA-65": {
        "family": AlgorithmFamily.ML_DSA,
        "threat": QuantumThreatType.QUANTUM_RESISTANT,
        "effective_classical_security": 192,
        "effective_quantum_security": 192,
        "replacement": "Current NIST Standard",
        "nist_standard": "FIPS 204",
        "urgency_weight": 0.0,
    },
    "LMS": {
        "family": AlgorithmFamily.LMS_XMSS,
        "threat": QuantumThreatType.QUANTUM_RESISTANT,
        "effective_classical_security": 256,
        "effective_quantum_security": 128,
        "replacement": "Stateful Hash Signature (Firmware/Boot)",
        "nist_standard": "NIST SP 800-208 / CNSA 2.0",
        "urgency_weight": 0.0,
    },
    "XMSS": {
        "family": AlgorithmFamily.LMS_XMSS,
        "threat": QuantumThreatType.QUANTUM_RESISTANT,
        "effective_classical_security": 256,
        "effective_quantum_security": 128,
        "replacement": "Stateful Hash Signature (Firmware/Boot)",
        "nist_standard": "NIST SP 800-208 / CNSA 2.0",
        "urgency_weight": 0.0,
    },
}

# Sensitivity Weights for Risk and Secrecy Horizon Defaults
SENSITIVITY_PROFILES: Final[Dict[DataSensitivity, Dict[str, Any]]] = {
    DataSensitivity.PUBLIC: {"weight": 0.1, "default_lifetime": 0.5, "sndl_criticality": 0.05},
    DataSensitivity.INTERNAL: {"weight": 0.3, "default_lifetime": 3.0, "sndl_criticality": 0.25},
    DataSensitivity.CONFIDENTIAL: {"weight": 0.6, "default_lifetime": 7.0, "sndl_criticality": 0.65},
    DataSensitivity.RESTRICTED: {"weight": 0.85, "default_lifetime": 15.0, "sndl_criticality": 0.90},
    DataSensitivity.CRITICAL_INFRASTRUCTURE: {"weight": 0.95, "default_lifetime": 25.0, "sndl_criticality": 0.98},
    DataSensitivity.TOP_SECRET: {"weight": 1.0, "default_lifetime": 30.0, "sndl_criticality": 1.00},
}

# ==============================================================================
# SECTION 2: DATA STRUCTURES & ENTERPRISE DOMAIN MODELS
# ==============================================================================

@dataclasses.dataclass
class CryptographicAsset:
    """Represents an audited enterprise system or asset utilizing cryptography."""
    asset_id: str
    name: str
    system_layer: SystemLayer
    algorithm_raw: str
    key_size: int
    data_sensitivity: DataSensitivity
    data_lifetime_years: float        # X in Mosca's Theorem
    migration_time_years: float       # Y in Mosca's Theorem
    owner: str
    environment: str                  # Production, Staging, Legacy, DMZ, etc.
    cnsa_category: CNSACategory
    dependencies: List[str] = dataclasses.field(default_factory=list)
    normalized_algorithm: str = "UNKNOWN"
    notes: str = ""

    def __post_init__(self) -> None:
        self.normalized_algorithm = self._normalize_algo(self.algorithm_raw, self.key_size)

    @staticmethod
    def _normalize_algo(raw: str, key_size: int) -> str:
        s = raw.strip().upper().replace(" ", "").replace("_", "-")
        if "RSA" in s:
            if key_size > 0:
                return f"RSA-{key_size}"
            for sz in ("1024", "2048", "3072", "4096"):
                if sz in s:
                    return f"RSA-{sz}"
            return "RSA-2048"
        if "ECDSA" in s or "P-256" in s or "P256" in s or "SECP256" in s:
            if "384" in s:
                return "ECDSA-P384"
            return "ECDSA-P256"
        if "ECDH" in s:
            if "384" in s:
                return "ECDH-P384"
            return "ECDH-P256"
        if "ED25519" in s:
            return "ED25519"
        if "AES" in s:
            if key_size in (128, 192, 256):
                return f"AES-{key_size}"
            if "128" in s:
                return "AES-128"
            if "192" in s:
                return "AES-192"
            return "AES-256"
        if "3DES" in s or "DES3" in s or "TDES" in s:
            return "3DES"
        if "SHA" in s:
            if "1" in s and "SHA-" not in s and "SHA1" in s:
                return "SHA-1"
            if "256" in s:
                return "SHA-256"
            if "384" in s:
                return "SHA-384"
            if "512" in s:
                return "SHA-384"
            return "SHA-256"
        if "LMS" in s:
            return "LMS"
        if "XMSS" in s:
            return "XMSS"
        if "ML-KEM" in s or "KYBER" in s:
            return "ML-KEM-768"
        if "ML-DSA" in s or "DILITHIUM" in s:
            return "ML-DSA-65"
        return raw.strip()

@dataclasses.dataclass
class MoscaEvaluation:
    """Results of applying Mosca's Theorem (X + Y > Z) to an asset."""
    asset_id: str
    x_shelf_life: float
    y_migration_time: float
    z_crqc_arrival: float
    mosca_sum: float
    delta_years: float               # (X + Y) - Z
    is_compromised: bool             # Mosca condition met (X + Y > Z)
    intercept_risk_year: float       # Year SNDL threat began or begins
    immediate_action_required: bool
    urgency_description: str

@dataclasses.dataclass
class CostEffortEstimate:
    """Estimated effort in engineering days and projected migration costs in USD."""
    asset_id: str
    engineering_days: float
    validation_testing_days: float
    compliance_audit_days: float
    total_person_days: float
    labor_cost_usd: float
    hardware_tooling_cost_usd: float
    total_cost_usd: float
    complexity_driver: str

@dataclasses.dataclass
class AssetRiskAssessment:
    """Full multidimensional risk profile for a single asset."""
    asset: CryptographicAsset
    mosca: MoscaEvaluation
    cost: CostEffortEstimate
    composite_risk_score: float      # Scale 0.0 - 100.0
    risk_tier: RiskTier
    cnsa_deadline_year: int
    cnsa_overdue: bool
    sndl_vulnerability_index: float  # Scale 0.0 - 1.0
    recommended_target_algo: str
    nist_guidance: str

@dataclasses.dataclass
class ScheduledMigrationTask:
    """Represents a scheduled project activity calculated by CPM."""
    task_id: str
    asset_id: str
    asset_name: str
    duration_months: float
    early_start_month: float
    early_finish_month: float
    late_start_month: float
    late_finish_month: float
    slack_months: float
    is_critical_path: bool
    start_year_fraction: float
    finish_year_fraction: float
    dependencies: List[str]

@dataclasses.dataclass
class MonteCarloSummary:
    """Statistical summary of the quantum computer arrival distribution."""
    num_iterations: int
    mean_year: float
    std_dev_years: float
    median_year: float
    p05_year: float
    p10_year: float
    p25_year: float
    p50_year: float
    p75_year: float
    p90_year: float
    p95_year: float
    p99_year: float
    prob_before_2030: float
    prob_before_2033: float
    prob_before_2035: float
    prob_before_2040: float
    raw_samples: List[float] = dataclasses.field(default_factory=list, repr=False)

# ==============================================================================
# SECTION 3: MONTE CARLO QUANTUM ARRIVAL SIMULATOR
# ==============================================================================

class QuantumArrivalSimulator:
    """
    Simulates the arrival distribution of a Cryptanalytically Relevant Quantum
    Computer (CRQC capable of breaking RSA-2048 / ECC-256 via Shor's Algorithm)
    using multiple statistical ensembles without external dependencies.
    """

    def __init__(self, seed: Optional[int] = 42) -> None:
        if seed is not None:
            random.seed(seed)

    @staticmethod
    def _sample_box_muller(mean: float, std_dev: float) -> float:
        """Pure-Python standard normal variate via Box-Muller transform."""
        u1 = max(1e-12, random.random())
        u2 = random.random()
        z0 = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
        return mean + (z0 * std_dev)

    @staticmethod
    def _sample_weibull(shape: float, scale: float) -> float:
        """Sample from Weibull distribution (hazard modeling for quantum tech)."""
        u = max(1e-12, random.random())
        return scale * ((-math.log(u)) ** (1.0 / shape))

    @staticmethod
    def _sample_lognormal(log_mean: float, log_std: float) -> float:
        """Sample from Log-Normal distribution."""
        z = QuantumArrivalSimulator._sample_box_muller(0.0, 1.0)
        return math.exp(log_mean + log_std * z)

    def run_simulation(
        self,
        iterations: int = 25000,
        model_type: str = "ensemble"
    ) -> MonteCarloSummary:
        """
        Runs Monte Carlo simulation for CRQC arrival year.
        Supported models:
          - 'ensemble': Weighted mixture of aggressive, consensus, and conservative.
          - 'weibull': Aging hazard rate model.
          - 'consensus': Centered around 2035 (Global Risk Institute survey aligned).
        """
        samples: List[float] = []

        for _ in range(iterations):
            if model_type == "weibull":
                # Shape 3.2, Scale 13.5 starting from 2024
                offset = self._sample_weibull(shape=3.2, scale=13.5)
                arrival = 2024.0 + offset
            elif model_type == "consensus":
                arrival = self._sample_box_muller(mean=2035.5, std_dev=3.2)
            else:
                # Expert Ensemble Mixture:
                # 25% Aggressive breakthroughs (mean ~2032, std ~2.2)
                # 50% Consensus roadmaps (mean ~2035, std ~2.8)
                # 25% Engineering stagnation (mean ~2041, std ~4.0)
                rand_choice = random.random()
                if rand_choice < 0.25:
                    arrival = self._sample_box_muller(2032.0, 2.2)
                elif rand_choice < 0.75:
                    arrival = self._sample_box_muller(2035.2, 2.8)
                else:
                    arrival = self._sample_box_muller(2040.5, 4.0)

            # Cap plausible physical lower bound at 2027.0
            arrival = max(2027.0, arrival)
            samples.append(arrival)

        samples.sort()
        n = len(samples)

        mean_val = statistics.mean(samples)
        std_val = statistics.stdev(samples) if n > 1 else 0.0

        def percentile(p: float) -> float:
            idx = int(p * (n - 1))
            return samples[idx]

        prob_2030 = sum(1 for s in samples if s <= 2030.0) / n
        prob_2033 = sum(1 for s in samples if s <= 2033.0) / n
        prob_2035 = sum(1 for s in samples if s <= 2035.0) / n
        prob_2040 = sum(1 for s in samples if s <= 2040.0) / n

        return MonteCarloSummary(
            num_iterations=n,
            mean_year=round(mean_val, 2),
            std_dev_years=round(std_val, 2),
            median_year=round(percentile(0.50), 2),
            p05_year=round(percentile(0.05), 2),
            p10_year=round(percentile(0.10), 2),
            p25_year=round(percentile(0.25), 2),
            p50_year=round(percentile(0.50), 2),
            p75_year=round(percentile(0.75), 2),
            p90_year=round(percentile(0.90), 2),
            p95_year=round(percentile(0.95), 2),
            p99_year=round(percentile(0.99), 2),
            prob_before_2030=round(prob_2030 * 100.0, 2),
            prob_before_2033=round(prob_2033 * 100.0, 2),
            prob_before_2035=round(prob_2035 * 100.0, 2),
            prob_before_2040=round(prob_2040 * 100.0, 2),
            raw_samples=samples,
        )

# ==============================================================================
# SECTION 4: MOSCA'S THEOREM & MULTI-FACTOR RISK ENGINE
# ==============================================================================

class MoscaAssessmentEngine:
    """
    Applies Dr. Michele Mosca's Theorem:
      If (X + Y > Z), the enterprise is ALREADY in a quantum compromise state.
      Where:
        X = Secrecy lifetime required for data (Data Shelf-Life)
        Y = Migration time required to re-engineer systems & replace algorithms
        Z = Time until CRQC deployment (Collapse Time)
      Store-Now-Decrypt-Later (SNDL) intercept window:
        T_risk = Year_CRQC - X
    """

    def __init__(self, target_crqc_year: float) -> None:
        self.target_crqc_year = target_crqc_year

    def evaluate_asset(self, asset: CryptographicAsset) -> MoscaEvaluation:
        x = asset.data_lifetime_years
        y = asset.migration_time_years
        z = max(0.1, self.target_crqc_year - CURRENT_YEAR)

        mosca_sum = x + y
        delta = mosca_sum - z
        is_compromised = (mosca_sum > z)

        # Year after which any recorded transmission will be decipherable
        intercept_risk_year = self.target_crqc_year - x

        immediate = False
        if is_compromised:
            urgency = (
                f"FAIL: Mosca inequality breached by {delta:.1f} years! "
                f"Data secrecy horizon ({x:.1f}y) + migration ({y:.1f}y) exceeds CRQC runway ({z:.1f}y)."
            )
            immediate = True
        elif delta > -2.0:
            urgency = (
                f"WARNING: Dangerous margin of safety! Remaining buffer is only {abs(delta):.1f} years."
            )
        else:
            urgency = f"PASS: Safe runway margin of {abs(delta):.1f} years before CRQC emergence."

        return MoscaEvaluation(
            asset_id=asset.asset_id,
            x_shelf_life=x,
            y_migration_time=y,
            z_crqc_arrival=round(z, 2),
            mosca_sum=round(mosca_sum, 2),
            delta_years=round(delta, 2),
            is_compromised=is_compromised,
            intercept_risk_year=round(intercept_risk_year, 1),
            immediate_action_required=immediate,
            urgency_description=urgency,
        )

class ParametricCostModel:
    """
    Estimates migration engineering effort, validation, compliance audit,
    and fiscal requirements based on system layer, complexity, and dependencies.
    """

    # Base person-days per architectural layer
    LAYER_EFFORT_DAYS: Final[Dict[SystemLayer, float]] = {
        SystemLayer.HARDWARE_HSM: 180.0,
        SystemLayer.FIRMWARE_BIOS: 220.0,
        SystemLayer.OPERATING_SYSTEM: 90.0,
        SystemLayer.NETWORK_TLS: 45.0,
        SystemLayer.MIDDLEWARE: 75.0,
        SystemLayer.APPLICATION: 110.0,
        SystemLayer.DATABASE_TDE: 130.0,
        SystemLayer.PKI_IDENTITY: 250.0,
    }

    # Blended loaded daily consulting & engineering rate
    BLENDED_DAILY_RATE: Final[float] = 1350.0  # USD

    @classmethod
    def estimate(
        cls,
        asset: CryptographicAsset,
        dependent_children_count: int = 0
    ) -> CostEffortEstimate:
        base_days = cls.LAYER_EFFORT_DAYS.get(asset.system_layer, 80.0)

        # Scale by migration duration input (longer planned migrations imply higher friction)
        time_scaling = 0.75 + (0.25 * asset.migration_time_years)

        # Dependency blast radius multiplier
        dep_scaling = 1.0 + (0.15 * len(asset.dependencies)) + (0.20 * dependent_children_count)

        # Environment sensitivity multiplier
        env_multiplier = 1.4 if "PROD" in asset.environment.upper() else 1.0

        eng_days = round(base_days * time_scaling * dep_scaling * env_multiplier, 1)
        val_days = round(eng_days * 0.40, 1)      # 40% verification and integration testing
        audit_days = round(eng_days * 0.20, 1)    # 20% security compliance & validation

        total_days = round(eng_days + val_days + audit_days, 1)
        labor_cost = round(total_days * cls.BLENDED_DAILY_RATE, 2)

        # Hardware/licensing tooling estimate
        hw_tooling = 0.0
        if asset.system_layer in (SystemLayer.HARDWARE_HSM, SystemLayer.PKI_IDENTITY):
            hw_tooling = 45000.0
        elif asset.system_layer == SystemLayer.NETWORK_TLS:
            hw_tooling = 12000.0

        total_cost = round(labor_cost + hw_tooling, 2)

        driver = (
            f"Layer: {asset.system_layer.value}, "
            f"Deps: {len(asset.dependencies)} upstream / {dependent_children_count} downstream"
        )

        return CostEffortEstimate(
            asset_id=asset.asset_id,
            engineering_days=eng_days,
            validation_testing_days=val_days,
            compliance_audit_days=audit_days,
            total_person_days=total_days,
            labor_cost_usd=labor_cost,
            hardware_tooling_cost_usd=hw_tooling,
            total_cost_usd=total_cost,
            complexity_driver=driver,
        )

class QuantumRiskScorer:
    """
    Computes a normalized 0-100 Multi-Factor Quantum Risk Score based on:
      1. Mosca Violation Severity (35%)
      2. Data Sensitivity & SNDL Criticality (25%)
      3. Algorithmic Vulnerability & Fragility (20%)
      4. CNSA 2.0 Compliance Overdue Status (10%)
      5. Dependency Blast Radius (10%)
    """

    def __init__(self, target_crqc_year: float) -> None:
        self.mosca_engine = MoscaAssessmentEngine(target_crqc_year)

    def assess(
        self,
        asset: CryptographicAsset,
        all_assets: Dict[str, CryptographicAsset],
        child_dependency_map: Dict[str, List[str]]
    ) -> AssetRiskAssessment:
        mosca_eval = self.mosca_engine.evaluate_asset(asset)
        downstream_count = len(child_dependency_map.get(asset.asset_id, []))
        cost_eval = ParametricCostModel.estimate(asset, downstream_count)

        # Retrieve crypto profile
        algo_profile = CRYPTO_KNOWLEDGE_BASE.get(
            asset.normalized_algorithm,
            {
                "threat": QuantumThreatType.SHOR_COMPLETE_BREAK,
                "urgency_weight": 0.85,
                "replacement": "ML-KEM-768 or ML-DSA-65",
                "nist_standard": "PQC Candidate",
            }
        )

        # Factor 1: Mosca Severity (0 - 35 pts)
        if mosca_eval.is_compromised:
            # Scale by how severely it is breached
            mosca_score = 25.0 + min(10.0, (mosca_eval.delta_years * 1.5))
        else:
            # Runway cushion score
            mosca_score = max(0.0, 20.0 - (abs(mosca_eval.delta_years) * 2.0))
        mosca_score = min(35.0, max(0.0, mosca_score))

        # Factor 2: Sensitivity & SNDL Criticality (0 - 25 pts)
        sens_data = SENSITIVITY_PROFILES.get(
            asset.data_sensitivity,
            {"weight": 0.5, "sndl_criticality": 0.5}
        )
        sndl_index = sens_data["sndl_criticality"]
        if mosca_eval.intercept_risk_year <= CURRENT_YEAR:
            # SNDL intercept vulnerability is ACTIVE TODAY!
            sndl_score = 25.0 * sndl_index
        else:
            years_until_sndl = mosca_eval.intercept_risk_year - CURRENT_YEAR
            sndl_score = max(0.0, 25.0 * sndl_index * math.exp(-0.15 * years_until_sndl))

        # Factor 3: Algorithmic Fragility (0 - 20 pts)
        algo_score = 20.0 * algo_profile["urgency_weight"]

        # Factor 4: CNSA 2.0 Deadlines (0 - 10 pts)
        _, cnsa_deadline = CNSA_MILESTONES.get(asset.cnsa_category, (2025, 2033))
        planned_completion = CURRENT_YEAR + asset.migration_time_years
        cnsa_overdue = planned_completion > cnsa_deadline
        if cnsa_overdue:
            cnsa_score = 10.0
        else:
            time_margin = cnsa_deadline - planned_completion
            cnsa_score = max(0.0, 10.0 - (time_margin * 2.0))

        # Factor 5: Blast Radius / Dependency Centrality (0 - 10 pts)
        total_connections = len(asset.dependencies) + (downstream_count * 2)
        blast_score = min(10.0, total_connections * 1.5)

        total_score = round(mosca_score + sndl_score + algo_score + cnsa_score + blast_score, 1)
        total_score = min(100.0, max(0.0, total_score))

        if total_score >= 80.0:
            tier = RiskTier.CRITICAL
        elif total_score >= 60.0:
            tier = RiskTier.HIGH
        elif total_score >= 40.0:
            tier = RiskTier.MEDIUM
        elif total_score >= 20.0:
            tier = RiskTier.LOW
        else:
            tier = RiskTier.SAFE

        return AssetRiskAssessment(
            asset=asset,
            mosca=mosca_eval,
            cost=cost_eval,
            composite_risk_score=total_score,
            risk_tier=tier,
            cnsa_deadline_year=cnsa_deadline,
            cnsa_overdue=cnsa_overdue,
            sndl_vulnerability_index=round(sndl_index, 2),
            recommended_target_algo=algo_profile["replacement"],
            nist_guidance=algo_profile["nist_standard"],
        )

# ==============================================================================
# SECTION 5: DEPENDENCY GRAPH & CRITICAL PATH METHOD (CPM) SCHEDULER
# ==============================================================================

class DependencyScheduler:
    """
    Constructs a topological Directed Acyclic Graph (DAG) of system migrations
    and computes the Critical Path Method (CPM) metrics:
      - Early Start (ES), Early Finish (EF)
      - Late Start (LS), Late Finish (LF)
      - Total Float / Slack
      - Critical Path Identification
    """

    def __init__(self, assessments: List[AssetRiskAssessment]) -> None:
        self.assessments = {a.asset.asset_id: a for a in assessments}
        self.tasks: Dict[str, ScheduledMigrationTask] = {}
        self.downstream_map: Dict[str, List[str]] = {aid: [] for aid in self.assessments}
        self._build_edges()

    def _build_edges(self) -> None:
        for aid, item in self.assessments.items():
            for dep in item.asset.dependencies:
                if dep in self.downstream_map:
                    self.downstream_map[dep].append(aid)

    def detect_cycles(self) -> List[List[str]]:
        """Tarjan / DFS cycle detection to prevent infinite deadlocks."""
        visited: Dict[str, int] = {}  # 0: unvisited, 1: visiting, 2: visited
        cycles: List[List[str]] = []
        stack: List[str] = []

        def dfs(node: str) -> None:
            visited[node] = 1
            stack.append(node)
            for neighbor in self.assessments[node].asset.dependencies:
                if neighbor not in self.assessments:
                    continue
                if visited.get(neighbor, 0) == 1:
                    cycle_idx = stack.index(neighbor)
                    cycles.append(stack[cycle_idx:] + [neighbor])
                elif visited.get(neighbor, 0) == 0:
                    dfs(neighbor)
            stack.pop()
            visited[node] = 2

        for aid in self.assessments:
            if visited.get(aid, 0) == 0:
                dfs(aid)
        return cycles

    def compute_schedule(self) -> List[ScheduledMigrationTask]:
        cycles = self.detect_cycles()
        if cycles:
            sys.stderr.write(f"[WARN] Dependency cycles detected: {cycles}. Severing circular links.\n")
            # Break cycles for scheduling safety
            for c in cycles:
                if len(c) >= 2:
                    from_node, to_node = c[0], c[1]
                    if to_node in self.assessments[from_node].asset.dependencies:
                        self.assessments[from_node].asset.dependencies.remove(to_node)

        # Re-initialize downstream map
        self.downstream_map = {aid: [] for aid in self.assessments}
        self._build_edges()

        # Step 1: Forward Pass (Early Start & Early Finish)
        # Duration in project months (1 year = 12 months)
        durations: Dict[str, float] = {
            aid: max(1.0, self.assessments[aid].asset.migration_time_years * 12.0)
            for aid in self.assessments
        }

        # In-degree calculation for topological sort
        in_degree = {aid: len(self.assessments[aid].asset.dependencies) for aid in self.assessments}
        zero_in = [aid for aid, deg in in_degree.items() if deg == 0]

        topo_order: List[str] = []
        q = list(zero_in)
        while q:
            curr = q.pop(0)
            topo_order.append(curr)
            for child in self.downstream_map[curr]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    q.append(child)

        # Handle any disconnected/unvisited components
        for aid in self.assessments:
            if aid not in topo_order:
                topo_order.append(aid)

        es: Dict[str, float] = {aid: 0.0 for aid in self.assessments}
        ef: Dict[str, float] = {}

        for aid in topo_order:
            max_pred = 0.0
            for dep in self.assessments[aid].asset.dependencies:
                if dep in ef:
                    max_pred = max(max_pred, ef[dep])
            es[aid] = max_pred
            ef[aid] = es[aid] + durations[aid]

        # Step 2: Backward Pass (Late Start & Late Finish)
        project_completion_months = max(ef.values()) if ef else 0.0
        lf: Dict[str, float] = {aid: project_completion_months for aid in self.assessments}
        ls: Dict[str, float] = {}

        for aid in reversed(topo_order):
            if self.downstream_map[aid]:
                min_succ = min(ls[child] for child in self.downstream_map[aid])
                lf[aid] = min_succ
            ls[aid] = lf[aid] - durations[aid]

        # Step 3: Slack & Critical Path
        scheduled_list: List[ScheduledMigrationTask] = []
        for aid in topo_order:
            slack = round(ls[aid] - es[aid], 2)
            is_critical = abs(slack) < 0.05
            start_yr = CURRENT_YEAR + (es[aid] / 12.0)
            finish_yr = CURRENT_YEAR + (ef[aid] / 12.0)

            task = ScheduledMigrationTask(
                task_id=f"TASK-{aid}",
                asset_id=aid,
                asset_name=self.assessments[aid].asset.name,
                duration_months=round(durations[aid], 1),
                early_start_month=round(es[aid], 1),
                early_finish_month=round(ef[aid], 1),
                late_start_month=round(ls[aid], 1),
                late_finish_month=round(lf[aid], 1),
                slack_months=max(0.0, slack),
                is_critical_path=is_critical,
                start_year_fraction=round(start_yr, 2),
                finish_year_fraction=round(finish_yr, 2),
                dependencies=list(self.assessments[aid].asset.dependencies),
            )
            self.tasks[aid] = task
            scheduled_list.append(task)

        # Sort roadmap by early start then risk score descending
        scheduled_list.sort(
            key=lambda t: (
                t.early_start_month,
                -self.assessments[t.asset_id].composite_risk_score
            )
        )
        return scheduled_list

# ==============================================================================
# SECTION 6: INGESTION, PARSING & SYNTHETIC DATA ENGINE
# ==============================================================================

class InventoryLoader:
    """
    Parses enterprise asset inventories from CSV or JSON format with
    flexible schema normalization.
    """

    CSV_HEADER_MAP: Final[Dict[str, str]] = {
        "id": "asset_id",
        "asset_id": "asset_id",
        "system_id": "asset_id",
        "name": "name",
        "system_name": "name",
        "system": "name",
        "layer": "system_layer",
        "system_layer": "system_layer",
        "type": "system_layer",
        "algorithm": "algorithm_raw",
        "algo": "algorithm_raw",
        "cipher": "algorithm_raw",
        "key_size": "key_size",
        "keysize": "key_size",
        "bits": "key_size",
        "sensitivity": "data_sensitivity",
        "data_sensitivity": "data_sensitivity",
        "classification": "data_sensitivity",
        "lifetime": "data_lifetime_years",
        "shelf_life": "data_lifetime_years",
        "data_lifetime_years": "data_lifetime_years",
        "migration_time": "migration_time_years",
        "migration_time_years": "migration_time_years",
        "migration_years": "migration_time_years",
        "owner": "owner",
        "environment": "environment",
        "env": "environment",
        "cnsa_category": "cnsa_category",
        "cnsa": "cnsa_category",
        "dependencies": "dependencies",
        "deps": "dependencies",
    }

    @classmethod
    def from_csv_string(cls, content: str) -> List[CryptographicAsset]:
        reader = csv.DictReader(content.splitlines())
        assets: List[CryptographicAsset] = []
        for row in reader:
            normalized_row = cls._map_row(row)
            if normalized_row:
                assets.append(cls._dict_to_asset(normalized_row))
        return assets

    @classmethod
    def from_json_string(cls, content: str) -> List[CryptographicAsset]:
        data = json.loads(content)
        if isinstance(data, dict) and "systems" in data:
            data = data["systems"]
        elif isinstance(data, dict) and "inventory" in data:
            data = data["inventory"]
        assets: List[CryptographicAsset] = []
        for item in data:
            normalized = cls._map_row(item)
            assets.append(cls._dict_to_asset(normalized))
        return assets

    @classmethod
    def _map_row(cls, raw: Dict[str, Any]) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        for k, v in raw.items():
            cleaned_k = k.strip().lower().replace(" ", "_")
            if cleaned_k in cls.CSV_HEADER_MAP:
                result[cls.CSV_HEADER_MAP[cleaned_k]] = v
        return result

    @classmethod
    def _dict_to_asset(cls, d: Dict[str, Any]) -> CryptographicAsset:
        asset_id = str(d.get("asset_id", f"SYS-{random.randint(1000, 9999)}")).strip()
        name = str(d.get("name", "Unnamed System")).strip()

        # Parse Layer
        raw_layer = str(d.get("system_layer", "APPLICATION")).strip().upper().replace(" ", "_")
        try:
            layer = SystemLayer[raw_layer]
        except KeyError:
            layer = SystemLayer.APPLICATION

        algo_raw = str(d.get("algorithm_raw", "RSA")).strip()

        try:
            key_size = int(float(d.get("key_size", 2048)))
        except (ValueError, TypeError):
            key_size = 2048

        # Parse Sensitivity
        raw_sens = str(d.get("data_sensitivity", "CONFIDENTIAL")).strip().upper().replace(" ", "_")
        try:
            sens = DataSensitivity[raw_sens]
        except KeyError:
            sens = DataSensitivity.CONFIDENTIAL

        try:
            lifetime = float(d.get("data_lifetime_years", 5.0))
        except (ValueError, TypeError):
            lifetime = 5.0

        try:
            migration = float(d.get("migration_time_years", 2.0))
        except (ValueError, TypeError):
            migration = 2.0

        owner = str(d.get("owner", "Enterprise SecOps")).strip()
        env = str(d.get("environment", "Production")).strip()

        # Parse CNSA Category
        raw_cnsa = str(d.get("cnsa_category", "CUSTOM_APPLICATIONS")).strip().upper().replace(" ", "_")
        try:
            cnsa = CNSACategory[raw_cnsa]
        except KeyError:
            cnsa = CNSACategory.CUSTOM_APPLICATIONS

        # Parse Dependencies
        deps_val = d.get("dependencies", [])
        if isinstance(deps_val, str):
            deps = [x.strip() for x in re.split(r"[;,| ]+", deps_val) if x.strip()]
        elif isinstance(deps_val, list):
            deps = [str(x).strip() for x in deps_val if str(x).strip()]
        else:
            deps = []

        return CryptographicAsset(
            asset_id=asset_id,
            name=name,
            system_layer=layer,
            algorithm_raw=algo_raw,
            key_size=key_size,
            data_sensitivity=sens,
            data_lifetime_years=lifetime,
            migration_time_years=migration,
            owner=owner,
            environment=env,
            cnsa_category=cnsa,
            dependencies=deps,
        )

def generate_benchmark_enterprise_inventory() -> List[CryptographicAsset]:
    """Generates a realistic enterprise-wide IT, Cloud, PKI & Defense topology."""
    return [
        CryptographicAsset(
            asset_id="PKI-ROOT-01",
            name="Enterprise Root CA & Trust Anchor",
            system_layer=SystemLayer.PKI_IDENTITY,
            algorithm_raw="RSA",
            key_size=4096,
            data_sensitivity=DataSensitivity.TOP_SECRET,
            data_lifetime_years=25.0,
            migration_time_years=4.5,
            owner="Identity & SecOps",
            environment="Production Offline Core",
            cnsa_category=CNSACategory.SOFTWARE_FIRMWARE,
            dependencies=[],
        ),
        CryptographicAsset(
            asset_id="PKI-SUB-02",
            name="Intermediate Issuing CA (TLS & S/MIME)",
            system_layer=SystemLayer.PKI_IDENTITY,
            algorithm_raw="RSA",
            key_size=2048,
            data_sensitivity=DataSensitivity.RESTRICTED,
            data_lifetime_years=12.0,
            migration_time_years=3.0,
            owner="Identity & SecOps",
            environment="Production Core",
            cnsa_category=CNSACategory.SOFTWARE_FIRMWARE,
            dependencies=["PKI-ROOT-01"],
        ),
        CryptographicAsset(
            asset_id="HSM-CORE-01",
            name="Payment & Transaction Signing HSM Cluster",
            system_layer=SystemLayer.HARDWARE_HSM,
            algorithm_raw="RSA",
            key_size=2048,
            data_sensitivity=DataSensitivity.TOP_SECRET,
            data_lifetime_years=15.0,
            migration_time_years=4.0,
            owner="FinTech Infra",
            environment="PCI-DSS Production Enclave",
            cnsa_category=CNSACategory.SOFTWARE_FIRMWARE,
            dependencies=[],
        ),
        CryptographicAsset(
            asset_id="VPN-GATEWAY-WAN",
            name="Global WAN IPsec & Edge VPN Mesh",
            system_layer=SystemLayer.NETWORK_TLS,
            algorithm_raw="ECDH-P256",
            key_size=256,
            data_sensitivity=DataSensitivity.RESTRICTED,
            data_lifetime_years=10.0,
            migration_time_years=2.5,
            owner="Network Engineering",
            environment="Edge DMZ",
            cnsa_category=CNSACategory.NETWORK_EQUIPMENT,
            dependencies=["PKI-SUB-02"],
        ),
        CryptographicAsset(
            asset_id="DATABASE-TDE-01",
            name="Core Banking Relational Ledger TDE",
            system_layer=SystemLayer.DATABASE_TDE,
            algorithm_raw="AES",
            key_size=128,
            data_sensitivity=DataSensitivity.CRITICAL_INFRASTRUCTURE,
            data_lifetime_years=30.0,
            migration_time_years=3.5,
            owner="Data Engineering",
            environment="Production Secure Zone",
            cnsa_category=CNSACategory.CUSTOM_APPLICATIONS,
            dependencies=["HSM-CORE-01"],
        ),
        CryptographicAsset(
            asset_id="AUTH-OAUTH-SSO",
            name="Enterprise Okta/OAuth Federation Gateway",
            system_layer=SystemLayer.APPLICATION,
            algorithm_raw="ECDSA-P256",
            key_size=256,
            data_sensitivity=DataSensitivity.CONFIDENTIAL,
            data_lifetime_years=5.0,
            migration_time_years=1.5,
            owner="IAM Team",
            environment="Cloud SaaS",
            cnsa_category=CNSACategory.WEB_TLS_CLOUDSERVICES,
            dependencies=["PKI-SUB-02"],
        ),
        CryptographicAsset(
            asset_id="API-GATEWAY-EXT",
            name="Customer Portal Reverse Proxy & TLS Terminator",
            system_layer=SystemLayer.NETWORK_TLS,
            algorithm_raw="ECDH-P256",
            key_size=256,
            data_sensitivity=DataSensitivity.CONFIDENTIAL,
            data_lifetime_years=7.0,
            migration_time_years=1.8,
            owner="Cloud Platforms",
            environment="AWS / Cloud DMZ",
            cnsa_category=CNSACategory.WEB_TLS_CLOUDSERVICES,
            dependencies=["AUTH-OAUTH-SSO", "PKI-SUB-02"],
        ),
        CryptographicAsset(
            asset_id="FIRMWARE-BOOT-01",
            name="Secure Boot UEFI & Baseboard Management Controllers",
            system_layer=SystemLayer.FIRMWARE_BIOS,
            algorithm_raw="RSA",
            key_size=2048,
            data_sensitivity=DataSensitivity.RESTRICTED,
            data_lifetime_years=12.0,
            migration_time_years=3.8,
            owner="Data Center Infra",
            environment="Hardware Fleet",
            cnsa_category=CNSACategory.SOFTWARE_FIRMWARE,
            dependencies=["PKI-ROOT-01"],
        ),
        CryptographicAsset(
            asset_id="STORAGE-SAN-ENC",
            name="Storage Area Network Fibre-Channel Encryption",
            system_layer=SystemLayer.HARDWARE_HSM,
            algorithm_raw="AES",
            key_size=256,
            data_sensitivity=DataSensitivity.CONFIDENTIAL,
            data_lifetime_years=8.0,
            migration_time_years=1.5,
            owner="Storage Operations",
            environment="Data Center Core",
            cnsa_category=CNSACategory.NETWORK_EQUIPMENT,
            dependencies=["HSM-CORE-01"],
        ),
        CryptographicAsset(
            asset_id="SWIFT-PAYMENT-GW",
            name="SWIFT Financial Messaging Connector",
            system_layer=SystemLayer.APPLICATION,
            algorithm_raw="RSA",
            key_size=2048,
            data_sensitivity=DataSensitivity.TOP_SECRET,
            data_lifetime_years=20.0,
            migration_time_years=3.2,
            owner="Treasury Ops",
            environment="Restricted Banking Zone",
            cnsa_category=CNSACategory.CUSTOM_APPLICATIONS,
            dependencies=["HSM-CORE-01", "API-GATEWAY-EXT"],
        ),
        CryptographicAsset(
            asset_id="LEGACY-MAINFRAME-EDI",
            name="Legacy Batch EDI Billing Connector",
            system_layer=SystemLayer.APPLICATION,
            algorithm_raw="3DES",
            key_size=168,
            data_sensitivity=DataSensitivity.RESTRICTED,
            data_lifetime_years=15.0,
            migration_time_years=5.0,
            owner="Legacy Systems",
            environment="On-Prem Mainframe",
            cnsa_category=CNSACategory.LEGACY_SYSTEMS,
            dependencies=[],
        ),
        CryptographicAsset(
            asset_id="BACKUP-TAPE-ARCHIVE",
            name="Cold Storage Vaulted Tape Offsite Backup",
            system_layer=SystemLayer.DATABASE_TDE,
            algorithm_raw="AES",
            key_size=128,
            data_sensitivity=DataSensitivity.TOP_SECRET,
            data_lifetime_years=35.0,
            migration_time_years=4.0,
            owner="Disaster Recovery",
            environment="Cold Storage Vault",
            cnsa_category=CNSACategory.LEGACY_SYSTEMS,
            dependencies=["DATABASE-TDE-01"],
        ),
    ]

# ==============================================================================
# SECTION 7: INLINE VECTOR GRAPHICS (SVG) RENDERING ENGINE
# ==============================================================================

class SvgChartEngine:
    """
    Renders pure standalone SVG charts without any dependencies like matplotlib.
    Includes histograms, risk matrices, and Gantt roadmap diagrams.
    """

    @staticmethod
    def render_histogram(
        summary: MonteCarloSummary,
        width: int = 860,
        height: int = 340
    ) -> str:
        """Draws probability distribution histogram with milestone callouts."""
        samples = summary.raw_samples
        if not samples:
            return ""

        min_val = math.floor(min(samples))
        max_val = math.ceil(max(samples))
        num_bins = 28
        bin_width = (max_val - min_val) / num_bins

        counts = [0] * num_bins
        for s in samples:
            idx = int((s - min_val) / bin_width)
            if idx >= num_bins:
                idx = num_bins - 1
            counts[idx] += 1

        max_count = max(counts) if counts else 1

        padding_l = 65
        padding_r = 40
        padding_t = 40
        padding_b = 60
        plot_w = width - padding_l - padding_r
        plot_h = height - padding_t - padding_b

        svg_parts: List[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'class="q-chart-svg" style="width:100%;height:auto;background:#0d1117;border-radius:8px;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;">',
            f'<text x="{padding_l}" y="25" fill="#f0f6fc" font-size="15" font-weight="600">CRQC Arrival Distribution (N={summary.num_iterations:,} Monte Carlo Simulations)</text>',
            f'<line x1="{padding_l}" y1="{padding_t + plot_h}" x2="{padding_l + plot_w}" y2="{padding_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>',
            f'<line x1="{padding_l}" y1="{padding_t}" x2="{padding_l}" y2="{padding_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>',
        ]

        # Draw Grid & Y labels
        for i in range(5):
            ratio = i / 4.0
            y_val = padding_t + plot_h - (ratio * plot_h)
            lbl = f"{int(ratio * max_count):,}"
            svg_parts.append(
                f'<line x1="{padding_l}" y1="{y_val}" x2="{padding_l + plot_w}" y2="{y_val}" stroke="#21262d" stroke-dasharray="3,3"/>'
            )
            svg_parts.append(
                f'<text x="{padding_l - 10}" y="{y_val + 4}" fill="#8b949e" font-size="11" text-anchor="end">{lbl}</text>'
            )

        # Draw Bins
        bar_w = plot_w / num_bins
        for i, count in enumerate(counts):
            bin_start = min_val + (i * bin_width)
            h = (count / max_count) * plot_h
            bx = padding_l + (i * bar_w)
            by = padding_t + plot_h - h

            color = "#1f6feb"
            if bin_start + bin_width <= 2030.0:
                color = "#da3633"  # Imminent Danger zone
            elif bin_start + bin_width <= 2035.0:
                color = "#d29922"  # Transition window

            svg_parts.append(
                f'<rect x="{bx + 1}" y="{by}" width="{max(1.0, bar_w - 2)}" height="{h}" fill="{color}" opacity="0.85">'
                f'<title>{bin_start:.1f} - {bin_start + bin_width:.1f}: {count:,} trials</title></rect>'
            )

        # Draw X-Axis Ticks
        for i in range(0, num_bins + 1, 4):
            val = min_val + (i * bin_width)
            x_coord = padding_l + (i * bar_w)
            svg_parts.append(
                f'<line x1="{x_coord}" y1="{padding_t + plot_h}" x2="{x_coord}" y2="{padding_t + plot_h + 6}" stroke="#8b949e"/>'
            )
            svg_parts.append(
                f'<text x="{x_coord}" y="{padding_t + plot_h + 20}" fill="#8b949e" font-size="11" text-anchor="middle">{int(val)}</text>'
            )

        # Draw P50 Median Line
        median_x = padding_l + ((summary.median_year - min_val) / (max_val - min_val)) * plot_w
        if padding_l <= median_x <= padding_l + plot_w:
            svg_parts.append(
                f'<line x1="{median_x}" y1="{padding_t}" x2="{median_x}" y2="{padding_t + plot_h}" stroke="#58a6ff" stroke-width="2" stroke-dasharray="4,4"/>'
            )
            svg_parts.append(
                f'<text x="{median_x}" y="{padding_t - 8}" fill="#58a6ff" font-size="11" font-weight="bold" text-anchor="middle">P50 (Median): {summary.median_year:.1f}</text>'
            )

        # Legend
        leg_x = padding_l + plot_w - 240
        svg_parts.extend([
            f'<rect x="{leg_x}" y="12" width="12" height="12" fill="#da3633"/>',
            f'<text x="{leg_x + 18}" y="22" fill="#8b949e" font-size="11">&le; 2030 (Critical)</text>',
            f'<rect x="{leg_x + 105}" y="12" width="12" height="12" fill="#d29922"/>',
            f'<text x="{leg_x + 123}" y="22" fill="#8b949e" font-size="11">2030-2035 (CNSA)</text>',
        ])

        svg_parts.append('</svg>')
        return "\n".join(svg_parts)

    @staticmethod
    def render_risk_matrix(assessments: List[AssetRiskAssessment], width: int = 860, height: int = 420) -> str:
        """Scatter plot showing Data Lifetime (X) vs Migration Time (Y) against CRQC horizon."""
        padding_l = 75
        padding_r = 40
        padding_t = 50
        padding_b = 65
        plot_w = width - padding_l - padding_r
        plot_h = height - padding_t - padding_b

        max_x = max(35.0, max((a.asset.data_lifetime_years for a in assessments), default=30.0))
        max_y = max(8.0, max((a.asset.migration_time_years for a in assessments), default=6.0))

        svg_parts: List[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'class="q-chart-svg" style="width:100%;height:auto;background:#0d1117;border-radius:8px;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;">',
            f'<text x="{padding_l}" y="28" fill="#f0f6fc" font-size="15" font-weight="600">Mosca Boundary Space (Data Secrecy X vs Migration Y)</text>',
            f'<line x1="{padding_l}" y1="{padding_t + plot_h}" x2="{padding_l + plot_w}" y2="{padding_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>',
            f'<line x1="{padding_l}" y1="{padding_t}" x2="{padding_l}" y2="{padding_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>',
            f'<text x="{padding_l + plot_w / 2}" y="{padding_t + plot_h + 45}" fill="#c9d1d9" font-size="12" text-anchor="middle">Data Secrecy Shelf-Life X (Years)</text>',
            f'<text x="20" y="{padding_t + plot_h / 2}" fill="#c9d1d9" font-size="12" text-anchor="middle" transform="rotate(-90, 20, {padding_t + plot_h / 2})">Migration Duration Y (Years)</text>',
        ]

        # X-Axis Ticks
        for step in range(0, int(max_x) + 5, 5):
            cx = padding_l + (step / max_x) * plot_w
            if cx <= padding_l + plot_w:
                svg_parts.append(f'<line x1="{cx}" y1="{padding_t}" x2="{cx}" y2="{padding_t + plot_h}" stroke="#21262d" stroke-dasharray="2,2"/>')
                svg_parts.append(f'<text x="{cx}" y="{padding_t + plot_h + 18}" fill="#8b949e" font-size="11" text-anchor="middle">{step}</text>')

        # Y-Axis Ticks
        for step in range(0, int(max_y) + 2, 2):
            cy = padding_t + plot_h - (step / max_y) * plot_h
            if cy >= padding_t:
                svg_parts.append(f'<line x1="{padding_l}" y1="{cy}" x2="{padding_l + plot_w}" y2="{cy}" stroke="#21262d" stroke-dasharray="2,2"/>')
                svg_parts.append(f'<text x="{padding_l - 10}" y="{cy + 4}" fill="#8b949e" font-size="11" text-anchor="end">{step}</text>')

        # Draw Mosca Danger Boundary Line: X + Y = Z (Assume representative Z=10)
        z_sample = 10.0
        # When X=0, Y=z_sample; when Y=0, X=z_sample
        p1_x = padding_l + (0.0 / max_x) * plot_w
        p1_y = padding_t + plot_h - (z_sample / max_y) * plot_h
        p2_x = padding_l + (z_sample / max_x) * plot_w
        p2_y = padding_t + plot_h - (0.0 / max_y) * plot_h

        svg_parts.append(
            f'<line x1="{p1_x}" y1="{p1_y}" x2="{p2_x}" y2="{p2_y}" stroke="#da3633" stroke-width="2.5" stroke-dasharray="5,5"/>'
        )
        svg_parts.append(
            f'<text x="{p2_x + 5}" y="{p2_y - 8}" fill="#da3633" font-size="11" font-weight="bold">Mosca Threshold (X + Y = {int(z_sample)}y)</text>'
        )

        # Plot Assets
        for item in assessments:
            cx = padding_l + (item.asset.data_lifetime_years / max_x) * plot_w
            cy = padding_t + plot_h - (item.asset.migration_time_years / max_y) * plot_h

            if item.risk_tier == RiskTier.CRITICAL:
                dot_color = "#f85149"
            elif item.risk_tier == RiskTier.HIGH:
                dot_color = "#d29922"
            elif item.risk_tier == RiskTier.MEDIUM:
                dot_color = "#e3b341"
            else:
                dot_color = "#2ea043"

            radius = 6.0 + (item.composite_risk_score / 15.0)

            svg_parts.append(
                f'<circle cx="{cx}" cy="{cy}" r="{radius:.1f}" fill="{dot_color}" opacity="0.82" stroke="#ffffff" stroke-width="1.2">'
                f'<title>{item.asset.asset_id}: {item.asset.name}\nScore: {item.composite_risk_score}\nX={item.asset.data_lifetime_years}y, Y={item.asset.migration_time_years}y</title>'
                f'</circle>'
            )
            svg_parts.append(
                f'<text x="{cx}" y="{cy - radius - 3}" fill="#c9d1d9" font-size="9.5" text-anchor="middle">{item.asset.asset_id}</text>'
            )

        svg_parts.append('</svg>')
        return "\n".join(svg_parts)

    @staticmethod
    def render_gantt_roadmap(tasks: List[ScheduledMigrationTask], width: int = 860) -> str:
        """Renders timeline Gantt diagram identifying critical path vs flexible slack."""
        row_h = 32
        header_h = 55
        padding_l = 210
        padding_r = 40
        height = header_h + (len(tasks) * row_h) + 40
        plot_w = width - padding_l - padding_r

        min_m = min((t.early_start_month for t in tasks), default=0.0)
        max_m = max((t.late_finish_month for t in tasks), default=60.0)
        span_m = max(1.0, max_m - min_m)

        svg_parts: List[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'class="q-chart-svg" style="width:100%;height:auto;background:#0d1117;border-radius:8px;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;">',
            f'<text x="20" y="28" fill="#f0f6fc" font-size="15" font-weight="600">Enterprise PQC Migration Roadmap (Critical Path Method)</text>',
        ]

        # Draw Year Milestones
        total_years = math.ceil(max_m / 12.0)
        for y in range(total_years + 1):
            mx = padding_l + ((y * 12.0 - min_m) / span_m) * plot_w
            yr_label = CURRENT_YEAR + y
            svg_parts.append(f'<line x1="{mx}" y1="{header_h}" x2="{mx}" y2="{height - 25}" stroke="#21262d" stroke-dasharray="2,2"/>')
            svg_parts.append(f'<text x="{mx}" y="{header_h - 10}" fill="#8b949e" font-size="11" text-anchor="middle">Jan {yr_label}</text>')

        # Draw Tasks
        for i, t in enumerate(tasks):
            y_pos = header_h + (i * row_h)
            # Label
            label_text = f"{t.asset_id}: {t.asset_name[:22]}"
            if len(t.asset_name) > 22:
                label_text += "…"
            svg_parts.append(f'<text x="{padding_l - 12}" y="{y_pos + 19}" fill="#c9d1d9" font-size="11" text-anchor="end">{label_text}</text>')

            # Row zebra striping
            if i % 2 == 1:
                svg_parts.append(f'<rect x="0" y="{y_pos}" width="{width}" height="{row_h}" fill="#161b22" opacity="0.4"/>')

            # Slack bar
            if t.slack_months > 0:
                slack_x = padding_l + ((t.early_finish_month - min_m) / span_m) * plot_w
                slack_w = (t.slack_months / span_m) * plot_w
                svg_parts.append(
                    f'<rect x="{slack_x}" y="{y_pos + 8}" width="{slack_w}" height="14" fill="#30363d" rx="3">'
                    f'<title>Slack: {t.slack_months:.1f} months</title></rect>'
                )

            # Main duration bar
            bar_x = padding_l + ((t.early_start_month - min_m) / span_m) * plot_w
            bar_w = max(4.0, (t.duration_months / span_m) * plot_w)
            bar_color = "#f85149" if t.is_critical_path else "#1f6feb"

            svg_parts.append(
                f'<rect x="{bar_x}" y="{y_pos + 6}" width="{bar_w}" height="18" fill="{bar_color}" rx="3">'
                f'<title>{t.asset_name}\nDuration: {t.duration_months:.1f}m\nCritical Path: {t.is_critical_path}</title>'
                f'</rect>'
            )

        # Legend at bottom
        leg_y = height - 12
        svg_parts.extend([
            f'<rect x="{padding_l}" y="{leg_y - 9}" width="12" height="10" fill="#f85149" rx="2"/>',
            f'<text x="{padding_l + 18}" y="{leg_y}" fill="#8b949e" font-size="11">Critical Path (Zero Float)</text>',
            f'<rect x="{padding_l + 160}" y="{leg_y - 9}" width="12" height="10" fill="#1f6feb" rx="2"/>',
            f'<text x="{padding_l + 178}" y="{leg_y}" fill="#8b949e" font-size="11">Standard Migration</text>',
            f'<rect x="{padding_l + 310}" y="{leg_y - 9}" width="12" height="10" fill="#30363d" rx="2"/>',
            f'<text x="{padding_l + 328}" y="{leg_y}" fill="#8b949e" font-size="11">Schedule Float / Slack</text>',
        ])

        svg_parts.append('</svg>')
        return "\n".join(svg_parts)

# ==============================================================================
# SECTION 8: COMPLIANCE ENGINE (NIST SP 800-208 & CNSA 2.0)
# ==============================================================================

class ComplianceAuditor:
    """Evaluates inventory compliance against NIST SP 800-208 and NSA CNSA 2.0."""

    @staticmethod
    def audit_cnsa_deadlines(assessments: List[AssetRiskAssessment]) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for a in assessments:
            asset = a.asset
            start_allowed, mandated_complete = CNSA_MILESTONES.get(asset.cnsa_category, (2025, 2033))
            projected_complete = CURRENT_YEAR + asset.migration_time_years

            status = "COMPLIANT"
            if projected_complete > mandated_complete:
                status = "BREACH_MANDATE"
            elif projected_complete > (mandated_complete - 2):
                status = "ELEVATED_RISK"

            results.append({
                "asset_id": asset.asset_id,
                "name": asset.name,
                "cnsa_category": asset.cnsa_category.value,
                "cnsa_mandate_year": mandated_complete,
                "projected_finish_year": round(projected_complete, 1),
                "status": status,
                "target_quantum_algorithm": a.recommended_target_algo,
            })
        return results

    @staticmethod
    def audit_nist_sp800_208(assessments: List[AssetRiskAssessment]) -> List[Dict[str, Any]]:
        """Audits stateful hash-based signatures for firmware, boot, and code signing."""
        sp800_candidates: List[Dict[str, Any]] = []
        for a in assessments:
            if a.asset.system_layer in (SystemLayer.FIRMWARE_BIOS, SystemLayer.HARDWARE_HSM):
                is_hash_stateful = a.asset.normalized_algorithm in ("LMS", "XMSS")
                recommendation = "LMS (SHA-256 / M=32 / H=10) or XMSS"
                sp800_candidates.append({
                    "asset_id": a.asset.asset_id,
                    "name": a.asset.name,
                    "layer": a.asset.system_layer.value,
                    "current_algorithm": a.asset.normalized_algorithm,
                    "is_sp800_208_compliant": is_hash_stateful,
                    "mandated_standard": "NIST SP 800-208",
                    "action_required": "Deploy LMS/XMSS Stateful Signatures" if not is_hash_stateful else "Compliant",
                })
        return sp800_candidates

# ==============================================================================
# SECTION 9: EXECUTIVE REPORT GENERATORS (HTML5 & MARKDOWN)
# ==============================================================================

class ReportGenerator:
    """Produces responsive HTML5 executive dashboards and Markdown reports."""

    @classmethod
    def generate_html(
        cls,
        assessments: List[AssetRiskAssessment],
        tasks: List[ScheduledMigrationTask],
        mc_summary: MonteCarloSummary,
        target_crqc_year: float,
    ) -> str:
        hist_svg = SvgChartEngine.render_histogram(mc_summary)
        matrix_svg = SvgChartEngine.render_risk_matrix(assessments)
        gantt_svg = SvgChartEngine.render_gantt_roadmap(tasks)

        total_cost = sum(a.cost.total_cost_usd for a in assessments)
        total_days = sum(a.cost.total_person_days for a in assessments)
        compromised_count = sum(1 for a in assessments if a.mosca.is_compromised)
        critical_count = sum(1 for a in assessments if a.risk_tier == RiskTier.CRITICAL)

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Quantum-Risk Assessment & Migration Roadmap (CNSA 2.0 / Mosca)</title>
<style>
  :root {{
    --bg-main: #0d1117;
    --bg-card: #161b22;
    --border: #30363d;
    --text-primary: #f0f6fc;
    --text-secondary: #8b949e;
    --accent-blue: #58a6ff;
    --accent-red: #f85149;
    --accent-yellow: #d29922;
    --accent-green: #2ea043;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background-color: var(--bg-main);
    color: var(--text-primary);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.5;
    padding: 24px;
  }}
  .q-container {{ max-width: 1400px; margin: 0 auto; }}
  header {{ margin-bottom: 24px; border-bottom: 1px solid var(--border); padding-bottom: 16px; }}
  h1 {{ font-size: 26px; font-weight: 700; color: var(--text-primary); }}
  .subtitle {{ color: var(--text-secondary); font-size: 14px; margin-top: 4px; }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
  }}
  .kpi-card {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px;
  }}
  .kpi-label {{ font-size: 12px; color: var(--text-secondary); text-transform: uppercase; letter-spacing: 0.5px; }}
  .kpi-value {{ font-size: 26px; font-weight: 700; margin-top: 6px; }}
  .kpi-subtext {{ font-size: 12px; color: var(--text-secondary); margin-top: 4px; }}
  .val-danger {{ color: var(--accent-red); }}
  .val-warning {{ color: var(--accent-yellow); }}
  .val-success {{ color: var(--accent-green); }}
  .val-blue {{ color: var(--accent-blue); }}
  .section-card {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 20px;
    margin-bottom: 24px;
  }}
  .section-title {{ font-size: 18px; font-weight: 600; margin-bottom: 14px; color: var(--text-primary); }}
  .chart-wrapper {{ margin-top: 12px; margin-bottom: 12px; overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; }}
  th {{ background: #21262d; color: var(--text-secondary); padding: 10px 12px; border-bottom: 1px solid var(--border); font-weight: 600; }}
  td {{ padding: 10px 12px; border-bottom: 1px solid var(--border); }}
  tr:hover {{ background-color: #1f242c; }}
  .badge {{
    display: inline-block;
    padding: 3px 8px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 600;
  }}
  .badge-CRITICAL {{ background: rgba(248,81,73,0.18); color: #f85149; border: 1px solid rgba(248,81,73,0.4); }}
  .badge-HIGH {{ background: rgba(210,153,34,0.18); color: #d29922; border: 1px solid rgba(210,153,34,0.4); }}
  .badge-MEDIUM {{ background: rgba(227,179,65,0.18); color: #e3b341; border: 1px solid rgba(227,179,65,0.4); }}
  .badge-LOW {{ background: rgba(46,160,67,0.18); color: #2ea043; border: 1px solid rgba(46,160,67,0.4); }}
  .badge-SAFE {{ background: rgba(88,166,255,0.18); color: #58a6ff; border: 1px solid rgba(88,166,255,0.4); }}
  footer {{ margin-top: 40px; text-align: center; font-size: 12px; color: var(--text-secondary); }}
</style>
</head>
<body>
<div class="q-container">
  <header>
    <h1>Quantum-Risk Assessment & Cryptographic Migration Plan</h1>
    <div class="subtitle">
      Evaluated under Dr. Michele Mosca's Theorem (X + Y &gt; Z), NSA CNSA 2.0 Mandates & NIST FIPS 203/204/205 Standards
    </div>
  </header>

  <!-- KPI SUMMARY -->
  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">CRQC Estimated Year (P50)</div>
      <div class="kpi-value val-blue">{mc_summary.median_year:.1f}</div>
      <div class="kpi-subtext">Monte Carlo Ensemble (StdDev: ±{mc_summary.std_dev_years:.1f}y)</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Active Mosca Breaches</div>
      <div class="kpi-value val-danger">{compromised_count} / {len(assessments)}</div>
      <div class="kpi-subtext">Systems where (X + Y &gt; Z) today</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Critical Risk Assets</div>
      <div class="kpi-value val-warning">{critical_count}</div>
      <div class="kpi-subtext">Immediate prioritization tier</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Estimated Migration Cost</div>
      <div class="kpi-value val-success">${total_cost:,.0f}</div>
      <div class="kpi-subtext">{total_days:,.0f} Person-Days Effort</div>
    </div>
  </div>

  <!-- MONTE CARLO SECTION -->
  <div class="section-card">
    <div class="section-title">1. Quantum Computer Arrival Timeline (Monte Carlo Simulator)</div>
    <p style="color:var(--text-secondary); font-size:13px; margin-bottom:12px;">
      Parametric probability density of Cryptanalytically Relevant Quantum Computer (CRQC) emergence based on {mc_summary.num_iterations:,} simulation runs.
      Probability of collapse before 2030: <strong style="color:var(--accent-red);">{mc_summary.prob_before_2030}%</strong>;
      before 2033 (CNSA 2.0 Web/Cloud deadline): <strong style="color:var(--accent-yellow);">{mc_summary.prob_before_2033}%</strong>;
      before 2035: <strong style="color:var(--accent-blue);">{mc_summary.prob_before_2035}%</strong>.
    </p>
    <div class="chart-wrapper">
      {hist_svg}
    </div>
  </div>

  <!-- MOSCA BOUNDARY SPACE -->
  <div class="section-card">
    <div class="section-title">2. Mosca's Inequality Evaluation Matrix (X vs Y)</div>
    <p style="color:var(--text-secondary); font-size:13px; margin-bottom:12px;">
      Systems positioned above or near the dashed boundary threshold (X + Y = Z) are in active failure.
      Store-Now-Decrypt-Later (SNDL) adversaries are actively intercepting ciphertexts for assets with long data lifetimes.
    </p>
    <div class="chart-wrapper">
      {matrix_svg}
    </div>
  </div>

  <!-- CPM ROADMAP GANTT -->
  <div class="section-card">
    <div class="section-title">3. Critical Path Method (CPM) Migration Roadmap</div>
    <p style="color:var(--text-secondary); font-size:13px; margin-bottom:12px;">
      Topologically scheduled engineering tasks. Red bars denote zero-slack activities on the Critical Path that govern total enterprise program duration.
    </p>
    <div class="chart-wrapper">
      {gantt_svg}
    </div>
  </div>

  <!-- DETAILED ASSET TABLE -->
  <div class="section-card">
    <div class="section-title">4. Comprehensive Enterprise Asset Risk Inventory</div>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Asset ID</th>
            <th>System Name</th>
            <th>Algorithm</th>
            <th>Layer</th>
            <th>X (Shelf-Life)</th>
            <th>Y (Migrate)</th>
            <th>Risk Score</th>
            <th>Tier</th>
            <th>CNSA 2.0 Mandate</th>
            <th>Target PQC Algorithm</th>
          </tr>
        </thead>
        <tbody>
"""
        for a in assessments:
            html += f"""          <tr>
            <td><strong>{a.asset.asset_id}</strong></td>
            <td>{a.asset.name}</td>
            <td><code>{a.asset.normalized_algorithm}</code></td>
            <td>{a.asset.system_layer.value}</td>
            <td>{a.asset.data_lifetime_years}y</td>
            <td>{a.asset.migration_time_years}y</td>
            <td><strong>{a.composite_risk_score}</strong></td>
            <td><span class="badge badge-{a.risk_tier.value}">{a.risk_tier.value}</span></td>
            <td>{a.cnsa_deadline_year} {'<span style="color:var(--accent-red);font-weight:bold;">(BREACH)</span>' if a.cnsa_overdue else 'OK'}</td>
            <td><strong>{a.recommended_target_algo}</strong> ({a.nist_guidance})</td>
          </tr>
"""
        html += f"""        </tbody>
      </table>
    </div>
  </div>

  <footer>
    Quantum Risk Assessment Engine • Generated on {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} • Standards Compliance: NIST FIPS 203/204/205, NIST SP 800-208, NSA CNSA 2.0
  </footer>
</div>
</body>
</html>
"""
        return html

    @classmethod
    def generate_markdown(
        cls,
        assessments: List[AssetRiskAssessment],
        tasks: List[ScheduledMigrationTask],
        mc_summary: MonteCarloSummary,
        target_crqc_year: float,
    ) -> str:
        total_cost = sum(a.cost.total_cost_usd for a in assessments)
        total_days = sum(a.cost.total_person_days for a in assessments)
        compromised = sum(1 for a in assessments if a.mosca.is_compromised)

        md: List[str] = [
            "# Quantum-Risk Assessment and Migration Plan",
            f"**Generated:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ",
            f"**Standards Reference:** NIST FIPS 203 / 204 / 205 | NIST SP 800-208 | NSA CNSA 2.0  ",
            f"**Target Simulation Year (CRQC P50):** {mc_summary.median_year}  ",
            "",
            "## 1. Executive Summary & KPIs",
            "",
            f"- **Total Audited Assets:** {len(assessments)}",
            f"- **Active Mosca Theorem Violations (X + Y > Z):** {compromised} ({round(compromised/len(assessments)*100, 1)}%)",
            f"- **Total Migration Effort:** {total_days:,.1f} Person-Days",
            f"- **Projected Capital Requirement:** ${total_cost:,.2f} USD",
            f"- **Monte Carlo Probability of CRQC before 2030:** {mc_summary.prob_before_2030}%",
            f"- **Monte Carlo Probability of CRQC before 2035:** {mc_summary.prob_before_2035}%",
            "",
            "## 2. Monte Carlo Quantum Arrival Timeline Statistics",
            "",
            "| Metric | Simulated Timeline | Interpretation |",
            "|---|---|---|",
            f"| Mean Arrival Year | {mc_summary.mean_year} | Expected value over ensemble |",
            f"| Std. Deviation | ±{mc_summary.std_dev_years} years | Estimation dispersion |",
            f"| 10th Percentile (P10) | {mc_summary.p10_year} | Aggressive quantum acceleration |",
            f"| 50th Percentile (P50) | {mc_summary.p50_year} | Consensus central milestone |",
            f"| 90th Percentile (P90) | {mc_summary.p90_year} | Conservative engineering bound |",
            "",
            "## 3. Prioritized Cryptographic Asset Inventory & Mosca Risk Analysis",
            "",
            "| Asset ID | System Name | Current Crypto | X (Shelf) | Y (Migr) | Mosca Delta | Score | Risk Tier | CNSA Mandate | Target NIST Algorithm |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]

        for a in assessments:
            status_cnsa = "BREACH" if a.cnsa_overdue else "COMPLIANT"
            md.append(
                f"| `{a.asset.asset_id}` | {a.asset.name} | `{a.asset.normalized_algorithm}` | "
                f"{a.asset.data_lifetime_years}y | {a.asset.migration_time_years}y | "
                f"{a.mosca.delta_years:+.1f}y | **{a.composite_risk_score}** | "
                f"`{a.risk_tier.value}` | {a.cnsa_deadline_year} ({status_cnsa}) | "
                f"{a.recommended_target_algo} |"
            )

        md.extend([
            "",
            "## 4. Critical Path Method (CPM) Migration Schedule",
            "",
            "| Task ID | Asset Name | Duration (Mo) | Early Start | Early Finish | Slack (Mo) | Critical Path? |",
            "|---|---|---|---|---|---|---|",
        ])

        for t in tasks:
            is_cp = "**YES (CRITICAL)**" if t.is_critical_path else "No"
            md.append(
                f"| `{t.task_id}` | {t.asset_name} | {t.duration_months} | "
                f"{t.start_year_fraction:.2f} | {t.finish_year_fraction:.2f} | "
                f"{t.slack_months:.1f} | {is_cp} |"
            )

        md.extend([
            "",
            "## 5. Cost and Effort Breakdown",
            "",
            "| Asset ID | Eng Days | Validation Days | Audit Days | Labor Cost (USD) | Hardware/Tools (USD) | Total Cost (USD) |",
            "|---|---|---|---|---|---|---|",
        ])

        for a in assessments:
            md.append(
                f"| `{a.asset.asset_id}` | {a.cost.engineering_days} | {a.cost.validation_testing_days} | "
                f"{a.cost.compliance_audit_days} | ${a.cost.labor_cost_usd:,.2f} | "
                f"${a.cost.hardware_tooling_cost_usd:,.2f} | **${a.cost.total_cost_usd:,.2f}** |"
            )

        return "\n".join(md)

# ==============================================================================
# SECTION 10: AUTOMATED SELF-TEST & VERIFICATION REGRESSION SUITE
# ==============================================================================

class SelfTestEngine:
    """Verifies numerical stability, scheduling logic, and compliance engines."""

    @classmethod
    def run_all_tests(cls) -> bool:
        print("[*] Running Q-RAMP Verification and Numerical Regression Suite...")

        # Test 1: Monte Carlo Sampler Bounds
        sim = QuantumArrivalSimulator(seed=12345)
        summary = sim.run_simulation(iterations=2000, model_type="ensemble")
        assert summary.num_iterations == 2000, "Monte Carlo sample count mismatch!"
        assert 2026.0 <= summary.mean_year <= 2048.0, f"MC mean out of bounds: {summary.mean_year}"
        assert summary.prob_before_2040 > summary.prob_before_2030, "CDF monotonicity violated!"
        print("  [✓] Test 1: Monte Carlo statistical bounds and CDF consistency passed.")

        # Test 2: Mosca Inequality Logic
        mosca_engine = MoscaAssessmentEngine(target_crqc_year=2035.0)
        # X=15, Y=3 -> X+Y=18. Z = 2035 - CURRENT_YEAR (e.g. 10y) -> Compromised!
        test_asset_bad = CryptographicAsset(
            asset_id="TEST-01",
            name="Compromised System",
            system_layer=SystemLayer.APPLICATION,
            algorithm_raw="RSA",
            key_size=2048,
            data_sensitivity=DataSensitivity.RESTRICTED,
            data_lifetime_years=15.0,
            migration_time_years=3.0,
            owner="SecOps",
            environment="Prod",
            cnsa_category=CNSACategory.CUSTOM_APPLICATIONS,
        )
        eval_bad = mosca_engine.evaluate_asset(test_asset_bad)
        assert eval_bad.is_compromised is True, "Mosca failure condition failed to trigger!"
        assert eval_bad.immediate_action_required is True, "Immediate flag failed!"

        test_asset_safe = CryptographicAsset(
            asset_id="TEST-02",
            name="Safe System",
            system_layer=SystemLayer.APPLICATION,
            algorithm_raw="AES",
            key_size=256,
            data_sensitivity=DataSensitivity.PUBLIC,
            data_lifetime_years=0.5,
            migration_time_years=0.5,
            owner="SecOps",
            environment="Prod",
            cnsa_category=CNSACategory.CUSTOM_APPLICATIONS,
        )
        eval_safe = mosca_engine.evaluate_asset(test_asset_safe)
        assert eval_safe.is_compromised is False, "Mosca safe condition false alarm!"
        print("  [✓] Test 2: Mosca inequality mathematical conditions verified.")

        # Test 3: CPM DAG Dependency Scheduling & Cycle Handling
        sample_assets = generate_benchmark_enterprise_inventory()
        scorer = QuantumRiskScorer(target_crqc_year=2035.0)
        dep_map: Dict[str, List[str]] = {}
        assessments = [
            scorer.assess(a, {x.asset_id: x for x in sample_assets}, dep_map)
            for a in sample_assets
        ]
        scheduler = DependencyScheduler(assessments)
        tasks = scheduler.compute_schedule()
        assert len(tasks) == len(sample_assets), "Task scheduler omitted assets!"

        # Verify topological ordering: dependencies must start before children
        task_dict = {t.asset_id: t for t in tasks}
        for t in tasks:
            for dep in t.dependencies:
                if dep in task_dict:
                    assert task_dict[dep].early_finish_month <= t.early_start_month + 1e-4, \
                        f"Topological violation: {dep} finishes after {t.asset_id} starts!"
        print("  [✓] Test 3: CPM DAG dependency schedule and topological ordering verified.")

        # Test 4: Report Generation Engine Integrity
        html_out = ReportGenerator.generate_html(assessments, tasks, summary, 2035.0)
        assert "<svg" in html_out and "</html>" in html_out, "HTML generation output truncated!"
        md_out = ReportGenerator.generate_markdown(assessments, tasks, summary, 2035.0)
        assert len(md_out) > 500, "Markdown output suspiciously small!"
        print("  [✓] Test 4: Pure SVG/HTML5 and Markdown report generation validated.")

        print("\n[+] ALL SYSTEM AUDIT AND REGRESSION TESTS PASSED CLEANLY.\n")
        return True

# ==============================================================================
# SECTION 11: CLI DISPATCHER & MAIN CONTROLLER
# ==============================================================================

def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Quantum-Risk Assessment and Migration Planner (Q-RAMP)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Execute embedded enterprise benchmark audit and generate HTML report
  python quantum_risk_planner.py --run-demo --output-html report.html

  # Export a sample CSV inventory template
  python quantum_risk_planner.py --generate-sample enterprise_inventory.csv

  # Assess a custom CSV file with 50,000 Monte Carlo runs
  python quantum_risk_planner.py --input enterprise_inventory.csv --simulations 50000 --output-html report.html

  # Run built-in regression test suite
  python quantum_risk_planner.py --run-tests
        """
    )

    parser.add_argument("--input", "-i", type=str, help="Path to input cryptographic inventory file (CSV or JSON)")
    parser.add_argument("--output-html", type=str, help="Path to write responsive HTML5 dashboard report")
    parser.add_argument("--output-md", type=str, help="Path to write executive Markdown report")
    parser.add_argument("--simulations", "-s", type=int, default=25000, help="Number of Monte Carlo iterations (default: 25000)")
    parser.add_argument("--model-type", type=str, choices=["ensemble", "weibull", "consensus"], default="ensemble", help="CRQC arrival probability distribution model")
    parser.add_argument("--target-year", type=float, help="Manual override for CRQC arrival year (bypasses Monte Carlo median)")
    parser.add_argument("--generate-sample", type=str, help="Generate an enterprise sample inventory file (CSV or JSON) and exit")
    parser.add_argument("--run-demo", action="store_true", help="Execute the built-in enterprise benchmark dataset")
    parser.add_argument("--run-tests", action="store_true", help="Execute automated unit tests and mathematical verifications")

    return parser

def export_sample_file(path: str) -> None:
    """Exports benchmark dataset to CSV or JSON format."""
    assets = generate_benchmark_enterprise_inventory()
    if path.lower().endswith(".json"):
        raw_list = []
        for a in assets:
            raw_list.append({
                "asset_id": a.asset_id,
                "name": a.name,
                "system_layer": a.system_layer.value,
                "algorithm": a.algorithm_raw,
                "key_size": a.key_size,
                "data_sensitivity": a.data_sensitivity.value,
                "data_lifetime_years": a.data_lifetime_years,
                "migration_time_years": a.migration_time_years,
                "owner": a.owner,
                "environment": a.environment,
                "cnsa_category": a.cnsa_category.value,
                "dependencies": a.dependencies,
            })
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"inventory": raw_list}, f, indent=2)
    else:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "asset_id", "name", "system_layer", "algorithm", "key_size",
                "data_sensitivity", "data_lifetime_years", "migration_time_years",
                "owner", "environment", "cnsa_category", "dependencies"
            ])
            for a in assets:
                writer.writerow([
                    a.asset_id,
                    a.name,
                    a.system_layer.value,
                    a.algorithm_raw,
                    a.key_size,
                    a.data_sensitivity.value,
                    a.data_lifetime_years,
                    a.migration_time_years,
                    a.owner,
                    a.environment,
                    a.cnsa_category.value,
                    ";".join(a.dependencies),
                ])
    print(f"[+] Sample cryptographic inventory successfully exported to: {path}")

def main() -> None:
    parser = build_cli_parser()
    args = parser.parse_args()

    if args.run_tests:
        success = SelfTestEngine.run_all_tests()
        sys.exit(0 if success else 1)

    if args.generate_sample:
        export_sample_file(args.generate_sample)
        sys.exit(0)

    # Ingestion phase
    assets: List[CryptographicAsset] = []
    if args.input:
        if not os.path.exists(args.input):
            sys.stderr.write(f"[-] Error: Input inventory file not found: {args.input}\n")
            sys.exit(1)
        with open(args.input, "r", encoding="utf-8") as f:
            content = f.read()
        if args.input.lower().endswith(".json"):
            assets = InventoryLoader.from_json_string(content)
        else:
            assets = InventoryLoader.from_csv_string(content)
        print(f"[+] Ingested {len(assets)} cryptographic assets from {args.input}")
    elif args.run_demo:
        assets = generate_benchmark_enterprise_inventory()
        print(f"[+] Loaded {len(assets)} enterprise assets from built-in benchmark dataset.")
    else:
        print("[!] No input file specified. Defaulting to built-in enterprise benchmark dataset.")
        print("    (Use --help to inspect command line options)")
        assets = generate_benchmark_enterprise_inventory()

    if not assets:
        sys.stderr.write("[-] Error: No assets loaded for assessment.\n")
        sys.exit(1)

    # Monte Carlo Quantum Arrival Timeline
    print(f"[*] Executing {args.simulations:,} Monte Carlo simulations ({args.model_type} ensemble)...")
    sim = QuantumArrivalSimulator(seed=2025)
    mc_summary = sim.run_simulation(iterations=args.simulations, model_type=args.model_type)

    crqc_target = args.target_year if args.target_year else mc_summary.median_year
    print(f"[+] Quantum Arrival P50 Baseline Established: {crqc_target:.2f} (StdDev: ±{mc_summary.std_dev_years:.2f}y)")

    # Downstream Dependency Mapping
    child_map: Dict[str, List[str]] = {a.asset_id: [] for a in assets}
    asset_dict = {a.asset_id: a for a in assets}
    for a in assets:
        for dep in a.dependencies:
            if dep in child_map:
                child_map[dep].append(a.asset_id)

    # Risk Scoring & Mosca Evaluation
    scorer = QuantumRiskScorer(target_crqc_year=crqc_target)
    assessments: List[AssetRiskAssessment] = []
    for a in assets:
        assessments.append(scorer.assess(a, asset_dict, child_map))

    # Dependency Scheduling (CPM)
    scheduler = DependencyScheduler(assessments)
    tasks = scheduler.compute_schedule()

    # Terminal Executive Summary
    critical_count = sum(1 for a in assessments if a.risk_tier == RiskTier.CRITICAL)
    compromised_count = sum(1 for a in assessments if a.mosca.is_compromised)
    total_cost = sum(a.cost.total_cost_usd for a in assessments)

    print("\n" + "=" * 80)
    print(" QUANTUM RISK ASSESSMENT EXECUTIVE SUMMARY")
    print("=" * 80)
    print(f" Audited Cryptographic Systems       : {len(assessments)}")
    print(f" Active Mosca Theorem Breaches (X+Y>Z): {compromised_count} (Compromised Today)")
    print(f" Critical Risk Systems (Immediate)   : {critical_count}")
    print(f" Estimated Total Program Cost        : ${total_cost:,.2f} USD")
    print(f" Estimated Total Engineering Days    : {sum(a.cost.total_person_days for a in assessments):,.1f} Person-Days")
    print(f" NSA CNSA 2.0 Deadline Violations    : {sum(1 for a in assessments if a.cnsa_overdue)}")
    print("-" * 80)

    # Top 5 Critical Vulnerabilities Table
    assessments.sort(key=lambda x: x.composite_risk_score, reverse=True)
    print(f"{'Asset ID':<18} {'System Name':<28} {'Score':<7} {'Tier':<10} {'Mosca Delta'}")
    print("-" * 80)
    for a in assessments[:5]:
        delta_str = f"{a.mosca.delta_years:+.1f}y"
        print(f"{a.asset.asset_id:<18} {a.asset.name[:26]:<28} {a.composite_risk_score:<7.1f} {a.risk_tier.value:<10} {delta_str}")
    print("=" * 80 + "\n")

    # Generate Reports
    if args.output_html:
        html_content = ReportGenerator.generate_html(assessments, tasks, mc_summary, crqc_target)
        with open(args.output_html, "w", encoding="utf-8") as f:
            f.write(html_content)
        print(f"[+] Responsive HTML5 dashboard report written to: {args.output_html}")

    if args.output_md:
        md_content = ReportGenerator.generate_markdown(assessments, tasks, mc_summary, crqc_target)
        with open(args.output_md, "w", encoding="utf-8") as f:
            f.write(md_content)
        print(f"[+] Executive Markdown report written to: {args.output_md}")

    if not args.output_html and not args.output_md:
        # Default report if none specified
        default_html = "quantum_risk_report.html"
        html_content = ReportGenerator.generate_html(assessments, tasks, mc_summary, crqc_target)
        with open(default_html, "w", encoding="utf-8") as f:
            f.write(html_content)
        print(f"[+] No output flag supplied. Generated default HTML report: {default_html}")

if __name__ == "__main__":
    main()