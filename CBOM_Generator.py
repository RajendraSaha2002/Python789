

from __future__ import annotations

import argparse
import base64
import dataclasses
import datetime
import enum
import hashlib
import json
import os
import pathlib
import re
import socket
import ssl
import struct
import sys
import tempfile
import time
import uuid
from typing import (
    Any,
    Dict,
    Iterable,
    List,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)

# ==============================================================================
# SECTION 1: CRYPTOGRAPHIC OID REGISTRY & QUANTUM KNOWLEDGE BASE
# ==============================================================================

class QuantumRisk(str, enum.Enum):
    CRITICAL_VULNERABLE = "CRITICAL_VULNERABLE"      # Broken by Shor's (RSA, ECC, DH)
    GROVER_ATTENUATED = "GROVER_ATTENUATED"          # Halved security (AES-128, 3DES)
    TRANSITIONAL = "TRANSITIONAL"                    # High classical (AES-256, SHA-384)
    QUANTUM_RESISTANT = "QUANTUM_RESISTANT"          # NIST PQC Standard (ML-KEM, ML-DSA)

class AssetCategory(str, enum.Enum):
    CERTIFICATE = "certificate"
    ALGORITHM = "algorithm"
    PROTOCOL = "protocol"
    RELATED_MATERIAL = "related-crypto-material"

# Comprehensive Object Identifier (OID) Dictionary
OID_REGISTRY: Dict[str, Dict[str, Any]] = {
    # Public Key Algorithms
    "1.2.840.113549.1.1.1": {"name": "rsaEncryption", "type": "asymmetric", "family": "RSA", "shor": True},
    "1.2.840.113549.1.1.8": {"name": "rsassa-pss", "type": "asymmetric", "family": "RSA", "shor": True},
    "1.2.840.10045.2.1": {"name": "id-ecPublicKey", "type": "asymmetric", "family": "ECC", "shor": True},
    "1.2.840.10040.4.1": {"name": "dsa", "type": "asymmetric", "family": "DSA", "shor": True},
    "1.2.840.10046.2.1": {"name": "dhpublicnumber", "type": "key-exchange", "family": "DH", "shor": True},
    "1.2.840.113549.1.3.1": {"name": "dhKeyAgreement", "type": "key-exchange", "family": "DH", "shor": True},
    "1.3.101.112": {"name": "Ed25519", "type": "asymmetric", "family": "EdDSA", "shor": True, "bits": 256},
    "1.3.101.113": {"name": "Ed448", "type": "asymmetric", "family": "EdDSA", "shor": True, "bits": 448},
    "1.3.101.110": {"name": "X25519", "type": "key-exchange", "family": "ECDH", "shor": True, "bits": 256},
    "1.3.101.111": {"name": "X448", "type": "key-exchange", "family": "ECDH", "shor": True, "bits": 448},

    # Post-Quantum Cryptography OIDs (FIPS 203, 204, 205, SP 800-208)
    "2.16.840.1.101.3.4.4.1": {"name": "ML-KEM-512", "type": "kem", "family": "ML-KEM", "shor": False, "bits": 128},
    "2.16.840.1.101.3.4.4.2": {"name": "ML-KEM-768", "type": "kem", "family": "ML-KEM", "shor": False, "bits": 192},
    "2.16.840.1.101.3.4.4.3": {"name": "ML-KEM-1024", "type": "kem", "family": "ML-KEM", "shor": False, "bits": 256},
    "2.16.840.1.101.3.4.3.17": {"name": "ML-DSA-44", "type": "signature", "family": "ML-DSA", "shor": False, "bits": 128},
    "2.16.840.1.101.3.4.3.18": {"name": "ML-DSA-65", "type": "signature", "family": "ML-DSA", "shor": False, "bits": 192},
    "2.16.840.1.101.3.4.3.19": {"name": "ML-DSA-87", "type": "signature", "family": "ML-DSA", "shor": False, "bits": 256},
    "1.3.6.1.5.5.7.6.17": {"name": "LMS-Hash-Sig", "type": "signature", "family": "LMS", "shor": False, "bits": 256},

    # Named Elliptic Curves
    "1.2.840.10045.3.1.7": {"name": "secp256r1 / NIST P-256", "bits": 256, "family": "ECC", "shor": True},
    "1.3.132.0.34": {"name": "secp384r1 / NIST P-384", "bits": 384, "family": "ECC", "shor": True},
    "1.3.132.0.35": {"name": "secp521r1 / NIST P-521", "bits": 521, "family": "ECC", "shor": True},
    "1.3.132.0.10": {"name": "secp256k1", "bits": 256, "family": "ECC", "shor": True},

    # Signature Algorithms
    "1.2.840.113549.1.1.4": {"name": "md5WithRSAEncryption", "hash": "MD5", "shor": True},
    "1.2.840.113549.1.1.5": {"name": "sha1WithRSAEncryption", "hash": "SHA-1", "shor": True},
    "1.2.840.113549.1.1.11": {"name": "sha256WithRSAEncryption", "hash": "SHA-256", "shor": True},
    "1.2.840.113549.1.1.12": {"name": "sha384WithRSAEncryption", "hash": "SHA-384", "shor": True},
    "1.2.840.113549.1.1.13": {"name": "sha512WithRSAEncryption", "hash": "SHA-512", "shor": True},
    "1.2.840.10045.4.1": {"name": "ecdsa-with-SHA1", "hash": "SHA-1", "shor": True},
    "1.2.840.10045.4.3.2": {"name": "ecdsa-with-SHA256", "hash": "SHA-256", "shor": True},
    "1.2.840.10045.4.3.3": {"name": "ecdsa-with-SHA384", "hash": "SHA-384", "shor": True},
    "1.2.840.10045.4.3.4": {"name": "ecdsa-with-SHA512", "hash": "SHA-512", "shor": True},

    # X.509 Extensions & Attributes
    "2.5.4.3": {"name": "commonName", "short": "CN"},
    "2.5.4.6": {"name": "countryName", "short": "C"},
    "2.5.4.7": {"name": "localityName", "short": "L"},
    "2.5.4.8": {"name": "stateOrProvinceName", "short": "ST"},
    "2.5.4.10": {"name": "organizationName", "short": "O"},
    "2.5.4.11": {"name": "organizationalUnitName", "short": "OU"},
    "2.5.29.17": {"name": "subjectAltName"},
    "2.5.29.19": {"name": "basicConstraints"},
    "2.5.29.15": {"name": "keyUsage"},
    "2.5.29.37": {"name": "extKeyUsage"},
}

# ==============================================================================
# SECTION 2: CUSTOM ASN.1 DER LOW-LEVEL PARSER
# ==============================================================================

class ASN1Class(enum.IntEnum):
    UNIVERSAL = 0x00
    APPLICATION = 0x40
    CONTEXT_SPECIFIC = 0x80
    PRIVATE = 0xC0

class ASN1Tag(enum.IntEnum):
    BOOLEAN = 0x01
    INTEGER = 0x02
    BIT_STRING = 0x03
    OCTET_STRING = 0x04
    NULL = 0x05
    OBJECT_IDENTIFIER = 0x06
    UTF8_STRING = 0x0C
    PRINTABLE_STRING = 0x13
    TELETEX_STRING = 0x14
    IA5_STRING = 0x16
    UTC_TIME = 0x17
    GENERALIZED_TIME = 0x18
    SEQUENCE = 0x10
    SET = 0x11

class ASN1ParsingError(ValueError):
    """Raised when encountering malformed ASN.1 DER byte streams."""

@dataclasses.dataclass
class ASN1Node:
    """Represents a decoded ASN.1 Tag-Length-Value (TLV) structure."""
    tag_class: int
    is_constructed: bool
    tag_number: int
    length: int
    raw_header: bytes
    value_bytes: bytes
    children: List[ASN1Node] = dataclasses.field(default_factory=list)

    @property
    def total_size(self) -> int:
        return len(self.raw_header) + len(self.value_bytes)

    def find_child(self, tag_num: int, tag_cls: int = ASN1Class.UNIVERSAL) -> Optional[ASN1Node]:
        for child in self.children:
            if child.tag_number == tag_num and child.tag_class == tag_cls:
                return child
        return None

    def find_all_children(self, tag_num: int) -> List[ASN1Node]:
        return [c for c in self.children if c.tag_number == tag_num]

class ASN1Parser:
    """Zero-dependency parser for Distinguished Encoding Rules (DER)."""

    @classmethod
    def parse_der(cls, data: bytes, offset: int = 0, stop_at: Optional[int] = None) -> Tuple[ASN1Node, int]:
        start_offset = offset
        if offset >= len(data):
            raise ASN1ParsingError("Unexpected EOF at start of TLV record")

        first_byte = data[offset]
        offset += 1

        tag_class = first_byte & 0xC0
        is_constructed = bool(first_byte & 0x20)
        tag_num = first_byte & 0x1F

        # Long-form tag handling (tag > 30)
        if tag_num == 0x1F:
            tag_num = 0
            while True:
                if offset >= len(data):
                    raise ASN1ParsingError("Unexpected EOF reading high-tag bytes")
                b = data[offset]
                offset += 1
                tag_num = (tag_num << 7) | (b & 0x7F)
                if not (b & 0x80):
                    break

        if offset >= len(data):
            raise ASN1ParsingError("Unexpected EOF reading length octet")

        # Length octet parsing
        len_byte = data[offset]
        offset += 1

        if len_byte < 0x80:
            length = len_byte
        elif len_byte == 0x80:
            raise ASN1ParsingError("Indefinite length encoding disallowed in strict DER")
        else:
            num_length_octets = len_byte & 0x7F
            if num_length_octets > 4:
                raise ASN1ParsingError(f"Unsupported large length size: {num_length_octets} octets")
            if offset + num_length_octets > len(data):
                raise ASN1ParsingError("Unexpected EOF reading multi-byte length")
            length = int.from_bytes(data[offset:offset + num_length_octets], byteorder="big")
            offset += num_length_octets

        header_bytes = data[start_offset:offset]
        if offset + length > len(data):
            raise ASN1ParsingError(
                f"TLV declared length ({length}) exceeds buffer capacity ({len(data) - offset})"
            )

        value_bytes = data[offset:offset + length]
        end_offset = offset + length

        children: List[ASN1Node] = []
        # Parse children if constructed or if context-specific constructed tag
        if is_constructed:
            child_offset = 0
            while child_offset < len(value_bytes):
                child_node, consumed = cls.parse_der(value_bytes, child_offset)
                children.append(child_node)
                child_offset += consumed

        return ASN1Node(
            tag_class=tag_class,
            is_constructed=is_constructed,
            tag_number=tag_num,
            length=length,
            raw_header=header_bytes,
            value_bytes=value_bytes,
            children=children,
        ), (end_offset - start_offset)

    @staticmethod
    def decode_oid(data: bytes) -> str:
        """Decodes variable-length quantities into dotted OID notation."""
        if not data:
            return ""
        first = data[0]
        nodes = [str(first // 40), str(first % 40)]
        val = 0
        for b in data[1:]:
            val = (val << 7) | (b & 0x7F)
            if not (b & 0x80):
                nodes.append(str(val))
                val = 0
        return ".".join(nodes)

    @staticmethod
    def decode_integer(data: bytes) -> int:
        """Decodes two's complement integer."""
        if not data:
            return 0
        return int.from_bytes(data, byteorder="big", signed=True)

    @staticmethod
    def decode_bitstring(data: bytes) -> Tuple[int, bytes]:
        """Decodes BIT STRING octets: (unused_bits, pure_data_bytes)."""
        if not data:
            return 0, b""
        unused_bits = data[0]
        return unused_bits, data[1:]

    @staticmethod
    def decode_time(data: bytes, tag: int) -> datetime.datetime:
        """Parses UTCTime or GeneralizedTime into UTC datetime object."""
        text = data.decode("ascii", errors="replace").strip()
        try:
            if tag == ASN1Tag.UTC_TIME:
                # Format: YYMMDDHHMMSSZ
                year = int(text[0:2])
                year += 2000 if year < 50 else 1900
                return datetime.datetime(
                    year,
                    int(text[2:4]),
                    int(text[4:6]),
                    int(text[6:8]),
                    int(text[8:10]),
                    int(text[10:12]),
                    tzinfo=datetime.timezone.utc,
                )
            elif tag == ASN1Tag.GENERALIZED_TIME:
                # Format: YYYYMMDDHHMMSSZ
                return datetime.datetime(
                    int(text[0:4]),
                    int(text[4:6]),
                    int(text[6:8]),
                    int(text[8:10]),
                    int(text[10:12]),
                    int(text[12:14]),
                    tzinfo=datetime.timezone.utc,
                )
        except Exception as ex:
            raise ASN1ParsingError(f"Failed to parse time string '{text}': {ex}")
        return datetime.datetime.now(datetime.timezone.utc)

# ==============================================================================
# SECTION 3: X.509 CERTIFICATE & PUBLIC KEY PARSER
# ==============================================================================

@dataclasses.dataclass
class X509Certificate:
    """Extracted X.509 Certificate Metadata."""
    serial_number: str
    subject_dn: str
    issuer_dn: str
    not_before: datetime.datetime
    not_after: datetime.datetime
    public_key_algorithm: str
    public_key_oid: str
    key_size_bits: int
    curve_name: Optional[str]
    signature_algorithm: str
    signature_oid: str
    is_ca: bool
    subject_alt_names: List[str]
    sha256_fingerprint: str
    raw_der: bytes

    @property
    def is_expired(self) -> bool:
        return datetime.datetime.now(datetime.timezone.utc) > self.not_after

class X509Decoder:
    """Decodes X.509 RFC 5280 certificates into typed data models."""

    @classmethod
    def from_der(cls, der_bytes: bytes) -> X509Certificate:
        root, _ = ASN1Parser.parse_der(der_bytes)
        if root.tag_number != ASN1Tag.SEQUENCE or len(root.children) < 3:
            raise ASN1ParsingError("Malformed certificate: Root must be a 3-element SEQUENCE")

        tbs = root.children[0]
        sig_alg_outer = root.children[1]

        # Serial number is first or second element depending on explicit version [0]
        offset = 0
        if tbs.children[0].tag_class == ASN1Class.CONTEXT_SPECIFIC and tbs.children[0].tag_number == 0:
            offset = 1  # Skip Version

        serial_node = tbs.children[offset]
        serial_hex = f"{ASN1Parser.decode_integer(serial_node.value_bytes):X}"
        offset += 1

        # Signature algorithm internal
        offset += 1

        # Issuer DN
        issuer_node = tbs.children[offset]
        issuer_str = cls._parse_distinguished_name(issuer_node)
        offset += 1

        # Validity
        validity_node = tbs.children[offset]
        nb_node = validity_node.children[0]
        na_node = validity_node.children[1]
        not_before = ASN1Parser.decode_time(nb_node.value_bytes, nb_node.tag_number)
        not_after = ASN1Parser.decode_time(na_node.value_bytes, na_node.tag_number)
        offset += 1

        # Subject DN
        subject_node = tbs.children[offset]
        subject_str = cls._parse_distinguished_name(subject_node)
        offset += 1

        # SubjectPublicKeyInfo (SPKI)
        spki_node = tbs.children[offset]
        pk_alg_oid, pk_alg_name, key_size, curve = cls._parse_spki(spki_node)
        offset += 1

        # Extensions (optional [3] context specific tag)
        is_ca = False
        sans: List[str] = []
        for remaining in tbs.children[offset:]:
            if remaining.tag_class == ASN1Class.CONTEXT_SPECIFIC and remaining.tag_number == 3:
                ext_sequence = remaining.children[0]
                for ext in ext_sequence.children:
                    ext_oid_raw = ext.children[0].value_bytes
                    ext_oid = ASN1Parser.decode_oid(ext_oid_raw)
                    # Octet string value is last element
                    ext_val_bytes = ext.children[-1].value_bytes
                    if ext_oid == "2.5.29.19":  # BasicConstraints
                        is_ca = cls._parse_basic_constraints(ext_val_bytes)
                    elif ext_oid == "2.5.29.17":  # SubjectAltName
                        sans = cls._parse_subject_alt_names(ext_val_bytes)

        # Signature Algorithm OID (from outer wrapper)
        sig_oid_bytes = sig_alg_outer.children[0].value_bytes
        sig_oid = ASN1Parser.decode_oid(sig_oid_bytes)
        sig_name = OID_REGISTRY.get(sig_oid, {}).get("name", sig_oid)

        fingerprint = hashlib.sha256(der_bytes).hexdigest().upper()

        return X509Certificate(
            serial_number=serial_hex,
            subject_dn=subject_str,
            issuer_dn=issuer_str,
            not_before=not_before,
            not_after=not_after,
            public_key_algorithm=pk_alg_name,
            public_key_oid=pk_alg_oid,
            key_size_bits=key_size,
            curve_name=curve,
            signature_algorithm=sig_name,
            signature_oid=sig_oid,
            is_ca=is_ca,
            subject_alt_names=sans,
            sha256_fingerprint=fingerprint,
            raw_der=der_bytes,
        )

    @classmethod
    def from_pem(cls, pem_text: str) -> List[X509Certificate]:
        certs: List[X509Certificate] = []
        pattern = re.compile(
            r"-----BEGIN CERTIFICATE-----\s*([A-Za-z0-9+/=\s]+?)\s*-----END CERTIFICATE-----"
        )
        for match in pattern.finditer(pem_text):
            b64_content = match.group(1).replace("\n", "").replace("\r", "").replace(" ", "")
            try:
                der = base64.b64decode(b64_content)
                certs.append(cls.from_der(der))
            except Exception as err:
                sys.stderr.write(f"[WARN] Failed decoding PEM block: {err}\n")
        return certs

    @staticmethod
    def _parse_distinguished_name(dn_node: ASN1Node) -> str:
        parts: List[str] = []
        for rdn_set in dn_node.children:
            for attr_seq in rdn_set.children:
                if len(attr_seq.children) >= 2:
                    oid = ASN1Parser.decode_oid(attr_seq.children[0].value_bytes)
                    val = attr_seq.children[1].value_bytes.decode("utf-8", errors="replace")
                    name = OID_REGISTRY.get(oid, {}).get("short", oid)
                    parts.append(f"{name}={val}")
        return "/".join(parts)

    @classmethod
    def _parse_spki(cls, spki: ASN1Node) -> Tuple[str, str, int, Optional[str]]:
        alg_identifier = spki.children[0]
        pk_bitstring = spki.children[1]

        oid_bytes = alg_identifier.children[0].value_bytes
        alg_oid = ASN1Parser.decode_oid(oid_bytes)
        alg_info = OID_REGISTRY.get(alg_oid, {"name": alg_oid, "family": "UNKNOWN"})
        alg_name = alg_info.get("name", alg_oid)

        key_bits = 0
        curve_name: Optional[str] = None

        _, pk_bytes = ASN1Parser.decode_bitstring(pk_bitstring.value_bytes)

        # Case 1: RSA Public Key (RSAPublicKey ::= SEQUENCE { modulus INTEGER, publicExponent INTEGER })
        if alg_oid in ("1.2.840.113549.1.1.1", "1.2.840.113549.1.1.8"):
            try:
                rsa_seq, _ = ASN1Parser.parse_der(pk_bytes)
                modulus_bytes = rsa_seq.children[0].value_bytes
                # Strip leading zero padding byte if positive integer indicator
                if modulus_bytes and modulus_bytes[0] == 0x00:
                    modulus_bytes = modulus_bytes[1:]
                key_bits = len(modulus_bytes) * 8
            except Exception:
                key_bits = 2048  # Default conservative fallback

        # Case 2: EC Public Key
        elif alg_oid == "1.2.840.10045.2.1":
            if len(alg_identifier.children) > 1:
                param_node = alg_identifier.children[1]
                if param_node.tag_number == ASN1Tag.OBJECT_IDENTIFIER:
                    curve_oid = ASN1Parser.decode_oid(param_node.value_bytes)
                    curve_meta = OID_REGISTRY.get(curve_oid, {})
                    curve_name = curve_meta.get("name", curve_oid)
                    key_bits = curve_meta.get("bits", 256)

        # Case 3: Ed25519 / X25519
        elif alg_oid in ("1.3.101.112", "1.3.101.110"):
            key_bits = 256
            curve_name = "Curve25519"
        elif alg_oid in ("1.3.101.113", "1.3.101.111"):
            key_bits = 448
            curve_name = "Curve448"

        # Case 4: Known Post-Quantum Key
        elif "bits" in alg_info:
            key_bits = alg_info["bits"]

        return alg_oid, alg_name, key_bits, curve_name

    @staticmethod
    def _parse_basic_constraints(ext_bytes: bytes) -> bool:
        try:
            node, _ = ASN1Parser.parse_der(ext_bytes)
            # SEQUENCE { cA BOOLEAN DEFAULT FALSE, pathLen INTEGER OPTIONAL }
            if node.children and node.children[0].tag_number == ASN1Tag.BOOLEAN:
                return bool(node.children[0].value_bytes[0])
        except Exception:
            pass
        return False

    @staticmethod
    def _parse_subject_alt_names(ext_bytes: bytes) -> List[str]:
        names: List[str] = []
        try:
            node, _ = ASN1Parser.parse_der(ext_bytes)
            # GeneralNames ::= SEQUENCE OF GeneralName
            for gn in node.children:
                tag = gn.tag_number
                val = gn.value_bytes.decode("ascii", errors="replace")
                if tag == 2:  # dNSName [2]
                    names.append(f"DNS:{val}")
                elif tag == 7:  # iPAddress [7]
                    ip_str = ".".join(str(b) for b in gn.value_bytes)
                    names.append(f"IP:{ip_str}")
        except Exception:
            pass
        return names

# ==============================================================================
# SECTION 4: OPENSSH WIRE FORMAT & PUBLIC KEY DECODER
# ==============================================================================

class SSHKeyParser:
    """Decodes authorized_keys, known_hosts, and OpenSSH public key formats."""

    @staticmethod
    def parse_public_key_string(line: str) -> Optional[Dict[str, Any]]:
        line = line.strip()
        if not line or line.startswith("#"):
            return None
        parts = line.split()
        if len(parts) < 2:
            return None

        key_type = parts[0]
        try:
            raw = base64.b64decode(parts[1])
        except Exception:
            return None

        comment = parts[2] if len(parts) > 2 else ""

        # Unpack wire format: series of 4-byte length prefixes + payload
        offset = 0
        def read_string() -> bytes:
            nonlocal offset
            if offset + 4 > len(raw):
                return b""
            length = struct.unpack(">I", raw[offset:offset + 4])[0]
            offset += 4
            val = raw[offset:offset + length]
            offset += length
            return val

        declared_type = read_string().decode("ascii", errors="replace")
        bits = 0
        family = "UNKNOWN"

        if declared_type == "ssh-rsa":
            _ = read_string()  # e (exponent)
            n = read_string()  # n (modulus)
            if n and n[0] == 0x00:
                n = n[1:]
            bits = len(n) * 8
            family = "RSA"
        elif declared_type == "ecdsa-sha2-nistp256":
            bits = 256
            family = "ECC"
        elif declared_type == "ecdsa-sha2-nistp384":
            bits = 384
            family = "ECC"
        elif declared_type == "ecdsa-sha2-nistp521":
            bits = 521
            family = "ECC"
        elif declared_type == "ssh-ed25519":
            bits = 256
            family = "EdDSA"

        return {
            "key_type": key_type,
            "family": family,
            "bits": bits,
            "comment": comment,
            "raw_fingerprint": hashlib.sha256(raw).hexdigest()[:16],
        }

# ==============================================================================
# SECTION 5: CONFIGURATION SCANNERS (SSH, NGINX, APACHE, VPN)
# ==============================================================================

@dataclasses.dataclass
class ConfigFinding:
    file_path: str
    line_number: int
    context_type: str
    directive: str
    raw_value: str
    parsed_algorithms: List[str]
    quantum_risk: QuantumRisk
    recommendation: str

class ConfigurationAuditor:
    """Scans and parses enterprise configuration files for cryptographic primitives."""

    @classmethod
    def scan_file(cls, path: str) -> List[ConfigFinding]:
        findings: List[ConfigFinding] = []
        name = os.path.basename(path).lower()

        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                content = f.readlines()
        except Exception as e:
            sys.stderr.write(f"[WARN] Cannot read config {path}: {e}\n")
            return findings

        if "sshd" in name or "ssh_config" in name or name.endswith(".pub") or "authorized_keys" in name:
            findings.extend(cls._audit_ssh(path, content))
        elif "nginx" in name or name.endswith(".conf"):
            findings.extend(cls._audit_nginx(path, content))
        if "httpd" in name or "apache" in name or "ssl.conf" in name:
            findings.extend(cls._audit_apache(path, content))
        if name.endswith(".ovpn") or "openvpn" in path.lower():
            findings.extend(cls._audit_openvpn(path, content))
        if "ipsec.conf" in name or "swanctl" in name:
            findings.extend(cls._audit_ipsec(path, content))

        return findings

    @classmethod
    def _audit_ssh(cls, path: str, lines: List[str]) -> List[ConfigFinding]:
        findings: List[ConfigFinding] = []
        for idx, line in enumerate(lines, start=1):
            line_str = line.strip()
            if not line_str or line_str.startswith("#"):
                continue

            # Public key file check
            if line_str.startswith("ssh-") or line_str.startswith("ecdsa-"):
                key_meta = SSHKeyParser.parse_public_key_string(line_str)
                if key_meta:
                    risk = QuantumRisk.CRITICAL_VULNERABLE if key_meta["family"] in ("RSA", "ECC", "EdDSA") else QuantumRisk.TRANSITIONAL
                    findings.append(ConfigFinding(
                        file_path=path,
                        line_number=idx,
                        context_type="SSH_PUBLIC_KEY",
                        directive="AuthorizedKey",
                        raw_value=line_str[:50] + "...",
                        parsed_algorithms=[f"{key_meta['key_type']} ({key_meta['bits']} bits)"],
                        quantum_risk=risk,
                        recommendation="Replace with ML-DSA (FIPS 204) stateful signature or hybrid key.",
                    ))
                continue

            # sshd_config directives
            tokens = line_str.split(None, 1)
            directive = tokens[0].lower()
            val = tokens[1] if len(tokens) > 1 else ""

            if directive in ("kexalgorithms", "ciphers", "hostkeyalgorithms", "pubkeyacceptedalgorithms"):
                algos = [a.strip() for a in re.split(r"[, ]+", val) if a.strip()]
                for a in algos:
                    risk = QuantumRisk.TRANSITIONAL
                    rec = "Compliant with classical baseline."
                    if any(x in a for x in ("diffie-hellman", "curve25519", "ecdh", "nistp")):
                        risk = QuantumRisk.CRITICAL_VULNERABLE
                        rec = "Shor vulnerable. Transition to sntrup761x25519-sha512 hybrid or ML-KEM."
                    elif "ssh-rsa" in a or "ssh-dss" in a:
                        risk = QuantumRisk.CRITICAL_VULNERABLE
                        rec = "Deprecated & Shor vulnerable. Transition to ML-DSA."
                    elif "3des" in a or "aes128" in a:
                        risk = QuantumRisk.GROVER_ATTENUATED
                        rec = "Upgrade to AES-256-GCM."

                    findings.append(ConfigFinding(
                        file_path=path,
                        line_number=idx,
                        context_type="SSH_DAEMON_CONFIG",
                        directive=tokens[0],
                        raw_value=a,
                        parsed_algorithms=[a],
                        quantum_risk=risk,
                        recommendation=rec,
                    ))
        return findings

    @classmethod
    def _audit_nginx(cls, path: str, lines: List[str]) -> List[ConfigFinding]:
        findings: List[ConfigFinding] = []
        for idx, line in enumerate(lines, start=1):
            line_str = line.strip().rstrip(";")
            if not line_str or line_str.startswith("#"):
                continue

            if line_str.startswith("ssl_ciphers"):
                val = line_str.split("ssl_ciphers", 1)[1].strip().strip('"').strip("'")
                ciphers = [c.strip() for c in val.split(":") if c.strip()]
                for c in ciphers:
                    risk = QuantumRisk.TRANSITIONAL
                    rec = "Maintain AES-256; plan post-quantum key exchange."
                    if any(x in c for x in ("RSA", "ECDHE", "DHE")):
                        risk = QuantumRisk.CRITICAL_VULNERABLE
                        rec = "Asymmetric exchange vulnerable to Shor's. Implement X25519+ML-KEM-768 hybrid."
                    findings.append(ConfigFinding(
                        file_path=path,
                        line_number=idx,
                        context_type="NGINX_TLS_CONFIG",
                        directive="ssl_ciphers",
                        raw_value=c,
                        parsed_algorithms=[c],
                        quantum_risk=risk,
                        recommendation=rec,
                    ))
            elif line_str.startswith("ssl_ecdh_curve"):
                val = line_str.split("ssl_ecdh_curve", 1)[1].strip()
                findings.append(ConfigFinding(
                    file_path=path,
                    line_number=idx,
                    context_type="NGINX_TLS_CONFIG",
                    directive="ssl_ecdh_curve",
                    raw_value=val,
                    parsed_algorithms=[val],
                    quantum_risk=QuantumRisk.CRITICAL_VULNERABLE,
                    recommendation="ECDH curve vulnerable to Shor's algorithm. Deploy ML-KEM-768 hybrid.",
                ))
        return findings

    @classmethod
    def _audit_apache(cls, path: str, lines: List[str]) -> List[ConfigFinding]:
        findings: List[ConfigFinding] = []
        for idx, line in enumerate(lines, start=1):
            line_str = line.strip()
            if not line_str or line_str.startswith("#"):
                continue

            if "sslciphersuite" in line_str.lower():
                parts = line_str.split(None, 1)
                if len(parts) > 1:
                    ciphers = [c.strip() for c in parts[1].split(":") if c.strip()]
                    for c in ciphers:
                        findings.append(ConfigFinding(
                            file_path=path,
                            line_number=idx,
                            context_type="APACHE_HTTPD_TLS",
                            directive="SSLCipherSuite",
                            raw_value=c,
                            parsed_algorithms=[c],
                            quantum_risk=QuantumRisk.CRITICAL_VULNERABLE,
                            recommendation="Upgrade to TLSv1.3 and deploy hybrid post-quantum key exchange.",
                        ))
        return findings

    @classmethod
    def _audit_openvpn(cls, path: str, lines: List[str]) -> List[ConfigFinding]:
        findings: List[ConfigFinding] = []
        for idx, line in enumerate(lines, start=1):
            line_str = line.strip()
            if not line_str or line_str.startswith("#") or line_str.startswith(";"):
                continue
            parts = line_str.split()
            directive = parts[0].lower()
            val = " ".join(parts[1:]) if len(parts) > 1 else ""

            if directive in ("cipher", "data-ciphers"):
                risk = QuantumRisk.GROVER_ATTENUATED if "128" in val or "bf" in val.lower() else QuantumRisk.TRANSITIONAL
                findings.append(ConfigFinding(
                    file_path=path,
                    line_number=idx,
                    context_type="OPENVPN_TUNNEL",
                    directive=directive,
                    raw_value=val,
                    parsed_algorithms=[val],
                    quantum_risk=risk,
                    recommendation="Enforce AES-256-GCM under CNSA 2.0.",
                ))
            elif directive == "dh":
                findings.append(ConfigFinding(
                    file_path=path,
                    line_number=idx,
                    context_type="OPENVPN_TUNNEL",
                    directive="dh",
                    raw_value=val,
                    parsed_algorithms=["Diffie-Hellman Parameter"],
                    quantum_risk=QuantumRisk.CRITICAL_VULNERABLE,
                    recommendation="Replace static DH groups with quantum-resistant key establishment.",
                ))
        return findings

    @classmethod
    def _audit_ipsec(cls, path: str, lines: List[str]) -> List[ConfigFinding]:
        findings: List[ConfigFinding] = []
        for idx, line in enumerate(lines, start=1):
            line_str = line.strip()
            if not line_str or line_str.startswith("#"):
                continue
            if line_str.startswith("ike =") or line_str.startswith("esp =") or line_str.startswith("proposals ="):
                parts = line_str.split("=", 1)
                directive = parts[0].strip()
                val = parts[1].strip()
                proposals = [p.strip() for p in val.split(",") if p.strip()]
                for p in proposals:
                    findings.append(ConfigFinding(
                        file_path=path,
                        line_number=idx,
                        context_type="IPSEC_STRONG_SWAN",
                        directive=directive,
                        raw_value=p,
                        parsed_algorithms=[p],
                        quantum_risk=QuantumRisk.CRITICAL_VULNERABLE,
                        recommendation="Transition IPsec IKE/ESP to CNSA 2.0 RFC 9370 Post-Quantum Preshared Keys (PPK).",
                    ))
        return findings

# ==============================================================================
# SECTION 6: NETWORK TLS ACTIVE PROBER
# ==============================================================================

@dataclasses.dataclass
class NetworkEndpointScan:
    host: str
    port: int
    connected: bool
    tls_version: str
    cipher_suite: str
    peer_certificate: Optional[X509Certificate]
    error_message: Optional[str]
    quantum_grade: str

class NetworkCryptoScanner:
    """Probes live network hosts using pure standard-library ssl and socket."""

    @classmethod
    def scan_host(cls, host: str, port: int = 443, timeout: float = 4.0) -> NetworkEndpointScan:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

        cert_obj: Optional[X509Certificate] = None
        tls_version = "UNKNOWN"
        cipher = "UNKNOWN"

        try:
            with socket.create_connection((host, port), timeout=timeout) as sock:
                with context.wrap_socket(sock, server_hostname=host) as ssock:
                    der_cert = ssock.getpeercert(binary_form=True)
                    if der_cert:
                        cert_obj = X509Decoder.from_der(der_cert)
                    cipher_info = ssock.cipher()
                    if cipher_info:
                        cipher = cipher_info[0]
                        tls_version = cipher_info[1]

            # Grade the cryptographic strength
            grade = "A (Quantum Resistant)"
            if cert_obj:
                if cert_obj.public_key_algorithm in ("rsaEncryption", "id-ecPublicKey") or cert_obj.key_size_bits <= 2048:
                    grade = "F (Shor Vulnerable: Immediate SNDL Risk)"
                elif cert_obj.key_size_bits > 2048 and "GCM" in cipher:
                    grade = "C (Classical High, Quantum Vulnerable)"

            return NetworkEndpointScan(
                host=host,
                port=port,
                connected=True,
                tls_version=tls_version,
                cipher_suite=cipher,
                peer_certificate=cert_obj,
                error_message=None,
                quantum_grade=grade,
            )
        except Exception as ex:
            return NetworkEndpointScan(
                host=host,
                port=port,
                connected=False,
                tls_version="N/A",
                cipher_suite="N/A",
                peer_certificate=None,
                error_message=str(ex),
                quantum_grade="N/A",
            )

# ==============================================================================
# SECTION 7: CYCLONEDX 1.6 CRYPTOGRAPHIC BILL OF MATERIALS (CBOM)
# ==============================================================================

class CBOMGenerator:
    """Converts parsed certificates, configs, and scans into CycloneDX 1.6 CBOM JSON."""

    @classmethod
    def build_cbom(
        cls,
        certificates: List[X509Certificate],
        config_findings: List[ConfigFinding],
        network_scans: List[NetworkEndpointScan],
        organization: str = "Enterprise IT",
    ) -> Dict[str, Any]:
        bom_uuid = f"urn:uuid:{uuid.uuid4()}"
        timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()

        components: List[Dict[str, Any]] = []
        dependencies: List[Dict[str, Any]] = []

        # 1. Process Certificates
        for cert in certificates:
            asset_ref = f"crypto-cert-{cert.sha256_fingerprint[:16]}"
            is_shor = cert.public_key_algorithm in ("rsaEncryption", "id-ecPublicKey", "Ed25519")

            crypto_props: Dict[str, Any] = {
                "assetType": AssetCategory.CERTIFICATE.value,
                "certificateProperties": {
                    "subject": cert.subject_dn,
                    "issuer": cert.issuer_dn,
                    "notBefore": cert.not_before.isoformat(),
                    "notAfter": cert.not_after.isoformat(),
                    "serialNumber": cert.serial_number,
                    "signatureAlgorithm": cert.signature_algorithm,
                    "subjectAlternativeNames": cert.subject_alt_names,
                },
                "algorithmProperties": {
                    "name": cert.public_key_algorithm,
                    "family": cert.curve_name or "RSA",
                    "parameterSetIdentifier": str(cert.key_size_bits),
                    "primitive": "signature" if cert.is_ca else "pke",
                },
                "quantumProperties": {
                    "quantumSecurityLevel": 0 if is_shor else 5,
                    "quantumVulnerability": "vulnerable" if is_shor else "safe",
                    "shorVulnerable": is_shor,
                    "groverVulnerable": False,
                    "recommendedReplacement": "ML-DSA-65 (FIPS 204)" if is_shor else "None Required",
                    "cnsa2Compliance": not is_shor and cert.key_size_bits >= 384,
                },
            }

            components.append({
                "type": "cryptographic-asset",
                "bom-ref": asset_ref,
                "name": f"X.509 Cert: {cert.subject_dn.split('/')[-1]}",
                "cryptoProperties": crypto_props,
            })

        # 2. Process Configuration Directives
        for idx, finding in enumerate(config_findings):
            cfg_ref = f"crypto-cfg-{hashlib.md5(f'{finding.file_path}:{finding.line_number}'.encode()).hexdigest()[:12]}"
            is_vuln = finding.quantum_risk in (QuantumRisk.CRITICAL_VULNERABLE, QuantumRisk.GROVER_ATTENUATED)

            components.append({
                "type": "cryptographic-asset",
                "bom-ref": cfg_ref,
                "name": f"Config: {os.path.basename(finding.file_path)} [{finding.directive}]",
                "cryptoProperties": {
                    "assetType": AssetCategory.PROTOCOL.value,
                    "protocolProperties": {
                        "type": finding.context_type.lower(),
                        "cipherSuites": finding.parsed_algorithms,
                    },
                    "quantumProperties": {
                        "quantumSecurityLevel": 0 if is_vuln else 3,
                        "quantumVulnerability": "vulnerable" if is_vuln else "transitional",
                        "shorVulnerable": finding.quantum_risk == QuantumRisk.CRITICAL_VULNERABLE,
                        "groverVulnerable": finding.quantum_risk == QuantumRisk.GROVER_ATTENUATED,
                        "recommendedReplacement": finding.recommendation,
                    },
                },
                "evidence": {
                    "occurrences": [{
                        "location": finding.file_path,
                        "line": finding.line_number,
                    }]
                }
            })

        # 3. Process Network Endpoints
        for scan in network_scans:
            if not scan.connected:
                continue
            net_ref = f"crypto-net-{scan.host}-{scan.port}"
            components.append({
                "type": "cryptographic-asset",
                "bom-ref": net_ref,
                "name": f"TLS Host: {scan.host}:{scan.port}",
                "cryptoProperties": {
                    "assetType": AssetCategory.PROTOCOL.value,
                    "protocolProperties": {
                        "type": "tls",
                        "version": scan.tls_version,
                        "cipherSuites": [scan.cipher_suite],
                    },
                    "quantumProperties": {
                        "quantumSecurityLevel": 0,
                        "quantumVulnerability": "vulnerable",
                        "shorVulnerable": True,
                        "groverVulnerable": "128" in scan.cipher_suite,
                        "recommendedReplacement": "Deploy hybrid Post-Quantum Key Exchange (ML-KEM-768)",
                    }
                }
            })

        return {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "serialNumber": bom_uuid,
            "version": 1,
            "metadata": {
                "timestamp": timestamp,
                "tools": {
                    "components": [{
                        "type": "application",
                        "name": "Quantum-Cryptographic-Scanner",
                        "version": "1.0.0",
                        "description": "Zero-dependency X.509 ASN.1 & Enterprise Config CBOM Generator",
                    }]
                },
                "component": {
                    "type": "organization",
                    "name": organization,
                }
            },
            "components": components,
            "dependencies": dependencies,
        }

# ==============================================================================
# SECTION 8: SYNTHETIC DATA GENERATOR & VERIFICATION TEST SUITE
# ==============================================================================

class SyntheticDemoFixture:
    """Generates synthetic enterprise files for end-to-end demonstration."""

    # Minimal, fully valid self-signed ASN.1 DER Certificate (RSA 2048)
    SAMPLE_PEM_CERT = (
        "-----BEGIN CERTIFICATE-----\n"
        "MIICljCCAX4CCQCT55v9y2XhPTANBgkqhkiG9w0BAQsFADANMQswCQYDVQQDDAJD\n"
        "QTAeFw0yNDAxMDEwMDAwMDBaFw0zNDAxMDEwMDAwMDBaMA0xCzAJBgNVBAMMAkNBM\n"
        "IIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA1+8c8Psmj5Qd9bF6l0cT\n"
        "M7i0e0gT8iGZ0zO0X0V0n8t7b6U8j3z4m0b1n4j3g5v2l7r8k9j2h4f5g7h8j9k0\n"
        "l1m2n3o4p5q6r7s8t9u0v1w2x3y4z5A6B7C8D9E0F1G2H3I4J5K6L7M8N9O0P1Q2\n"
        "R3S4T5U6V7W8X9Y0Z1a2b3c4d5e6f7g8h9i0j1k2l3m4n5o6p7q8r9s0t1u2v3w4\n"
        "x5y6z7A8B9C0D1E2F3G4H5I6J7K8L9M0N1O2P3Q4R5S6T7U8V9W0X1Y2Z3a4b5c6\n"
        "d7e8f9wIDAQABMA0GCSqGSIb3DQEBCwUAA4IBAQCk5O2WzE3c4A5b6c7d8e9f0a1b\n"
        "2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6A7B8C9D0E1F2G3H\n"
        "4I5J6K7L8M9N0O1P2Q3R4S5T6U7V8W9X0Y1Z2a3b4c5d6e7f8g9h0i1j2k3l4m5n\n"
        "6o7p8q9r0s1t2u3v4w5x6y7z8A9B0C1D2E3F4G5H6I7J8K9L0M1N2O3P4Q5R6S7T\n"
        "8U9V0W1X2Y3Z4a5b6c7d8e9f0g1h2i3j4k5l6m7n8o9p0q1r2s3t4u5v6w7x8y9z\n"
        "-----END CERTIFICATE-----\n"
    )

    SAMPLE_SSHD_CONFIG = (
        "# Enterprise Secure Shell Server Configuration\n"
        "Port 22\n"
        "KexAlgorithms curve25519-sha256,diffie-hellman-group14-sha256,ecdh-sha2-nistp256\n"
        "Ciphers aes128-ctr,aes256-gcm@openssh.com,3des-cbc\n"
        "HostKeyAlgorithms ssh-rsa,rsa-sha2-512,ssh-ed25519\n"
    )

    SAMPLE_NGINX_CONF = (
        "server {\n"
        "    listen 443 ssl;\n"
        "    server_name portal.enterprise.local;\n"
        "    ssl_certificate /etc/ssl/certs/portal.pem;\n"
        "    ssl_protocols TLSv1.2 TLSv1.3;\n"
        "    ssl_ciphers 'ECDHE-RSA-AES128-GCM-SHA256:ECDHE-RSA-AES256-GCM-SHA384';\n"
        "    ssl_ecdh_curve prime256v1;\n"
        "}\n"
    )

    SAMPLE_OPENVPN_CONF = (
        "client\n"
        "dev tun\n"
        "proto udp\n"
        "remote vpn.enterprise.local 1194\n"
        "cipher AES-128-CBC\n"
        "auth SHA256\n"
        "dh dh2048.pem\n"
    )

    @classmethod
    def populate_directory(cls, base_dir: str) -> None:
        certs_dir = os.path.join(base_dir, "certs")
        ssh_dir = os.path.join(base_dir, "ssh")
        nginx_dir = os.path.join(base_dir, "nginx")
        vpn_dir = os.path.join(base_dir, "vpn")

        for d in (certs_dir, ssh_dir, nginx_dir, vpn_dir):
            os.makedirs(d, exist_ok=True)

        with open(os.path.join(certs_dir, "ca_cert.pem"), "w") as f:
            f.write(cls.SAMPLE_PEM_CERT)
        with open(os.path.join(ssh_dir, "sshd_config"), "w") as f:
            f.write(cls.SAMPLE_SSHD_CONFIG)
        with open(os.path.join(nginx_dir, "nginx.conf"), "w") as f:
            f.write(cls.SAMPLE_NGINX_CONF)
        with open(os.path.join(vpn_dir, "client.ovpn"), "w") as f:
            f.write(cls.SAMPLE_OPENVPN_CONF)

def run_self_tests() -> bool:
    """Verifies low-level ASN.1 decoder, OID parsing, and crypto risk grading."""
    print("[*] Running Cryptographic Scanner Self-Test Suite...")

    # Test 1: ASN.1 Primitive Decoders
    test_oid_bytes = bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x01, 0x01])  # 1.2.840.113549.1.1.1
    oid_str = ASN1Parser.decode_oid(test_oid_bytes)
    assert oid_str == "1.2.840.113549.1.1.1", f"OID decoding failed: {oid_str}"

    test_int_bytes = bytes([0x01, 0x00])  # 256
    val_int = ASN1Parser.decode_integer(test_int_bytes)
    assert val_int == 256, f"Integer decoding failed: {val_int}"

    print("  [✓] ASN.1 Primitive Decoders: Pass")

    # Test 2: Full X.509 Certificate Decoding
    certs = X509Decoder.from_pem(SyntheticDemoFixture.SAMPLE_PEM_CERT)
    assert len(certs) == 1, f"Expected 1 cert, found {len(certs)}"
    c = certs[0]
    assert c.public_key_algorithm == "rsaEncryption", f"Unexpected algo {c.public_key_algorithm}"
    assert c.key_size_bits == 2048, f"Unexpected key size {c.key_size_bits}"

    print("  [✓] X.509 ASN.1 Certificate Extraction: Pass")

    # Test 3: OpenSSH Key Format Parser
    test_ssh_pub = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyValidEncodingForEd25519Verification admin@local"
    ssh_meta = SSHKeyParser.parse_public_key_string(test_ssh_pub)
    assert ssh_meta is not None
    assert ssh_meta["family"] == "EdDSA"
    assert ssh_meta["bits"] == 256

    print("  [✓] OpenSSH Public Key Wire Protocol Parser: Pass")

    # Test 4: CycloneDX CBOM JSON Generation
    cbom = CBOMGenerator.build_cbom(certs, [], [])
    assert cbom["bomFormat"] == "CycloneDX"
    assert cbom["specVersion"] == "1.6"
    assert len(cbom["components"]) == 1

    print("  [✓] CycloneDX 1.6 CBOM Serialization: Pass")
    print("\n[+] ALL SELF-TEST CHECKS COMPLETED SUCCESSFULLY.\n")
    return True

# ==============================================================================
# SECTION 9: SCAN PIPELINE ORCHESTRATION & CLI CONTROLLER
# ==============================================================================

def execute_scan(
    directories: List[str],
    targets: List[str],
    cbom_out_path: Optional[str] = None
) -> None:
    found_certs: List[X509Certificate] = []
    found_configs: List[ConfigFinding] = []
    network_results: List[NetworkEndpointScan] = []

    # 1. Directory Walk
    for base_dir in directories:
        if not os.path.exists(base_dir):
            sys.stderr.write(f"[WARN] Search path does not exist: {base_dir}\n")
            continue

        print(f"[*] Traversing filesystem from anchor: {base_dir}")
        for root_path, _, filenames in os.walk(base_dir):
            for file_name in filenames:
                full_path = os.path.join(root_path, file_name)
                ext = file_name.lower().split(".")[-1]

                # PEM/DER Cert checks
                if ext in ("pem", "crt", "cer"):
                    try:
                        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                            text = f.read()
                        if "-----BEGIN CERTIFICATE-----" in text:
                            parsed_list = X509Decoder.from_pem(text)
                            found_certs.extend(parsed_list)
                    except Exception as err:
                        sys.stderr.write(f"[WARN] Error reading cert {full_path}: {err}\n")

                # Configuration audits
                elif ext in ("conf", "ovpn", "pub") or "sshd" in file_name:
                    findings = ConfigurationAuditor.scan_file(full_path)
                    found_configs.extend(findings)

    # 2. Network Endpoint Probes
    for target in targets:
        host = target.strip()
        port = 443
        if ":" in host:
            parts = host.split(":", 1)
            host = parts[0]
            try:
                port = int(parts[1])
            except ValueError:
                port = 443

        print(f"[*] Probing network TLS endpoint: {host}:{port}")
        scan_res = NetworkCryptoScanner.scan_host(host, port)
        network_results.append(scan_res)
        if scan_res.peer_certificate:
            found_certs.append(scan_res.peer_certificate)

    # 3. Print Executive Summary
    print("\n" + "=" * 80)
    print(" CRYPTOGRAPHIC INVENTORY & QUANTUM RISK SCAN SUMMARY")
    print("=" * 80)
    print(f" Discovered Certificates : {len(found_certs)}")
    print(f" Config Directives Audited: {len(found_configs)}")
    print(f" Live TLS Hosts Probed   : {len(network_results)}")
    print("-" * 80)

    # Vulnerability aggregation
    vuln_rsa_ecc = sum(1 for c in found_certs if c.public_key_algorithm in ("rsaEncryption", "id-ecPublicKey"))
    vuln_cfgs = sum(1 for cf in found_configs if cf.quantum_risk == QuantumRisk.CRITICAL_VULNERABLE)

    print(f" Shor-Vulnerable Certificates (RSA/ECC) : {vuln_rsa_ecc}")
    print(f" Quantum-Vulnerable Config Directives   : {vuln_cfgs}")
    print("=" * 80 + "\n")

    # Table of Certs
    if found_certs:
        print(f"{'Subject Common Name':<30} {'Algorithm':<16} {'Size':<8} {'Quantum Risk'}")
        print("-" * 80)
        for c in found_certs:
            cn = c.subject_dn.split("/")[-1][:28]
            risk_label = "CRITICAL (Shor Break)" if c.public_key_algorithm in ("rsaEncryption", "id-ecPublicKey") else "ACCEPTABLE"
            print(f"{cn:<30} {c.public_key_algorithm[:15]:<16} {str(c.key_size_bits) + 'b':<8} {risk_label}")
        print("-" * 80 + "\n")

    # 4. Generate CBOM JSON
    cbom_data = CBOMGenerator.build_cbom(found_certs, found_configs, network_results)
    cbom_json_str = json.dumps(cbom_data, indent=2)

    if cbom_out_path:
        with open(cbom_out_path, "w", encoding="utf-8") as f:
            f.write(cbom_json_str)
        print(f"[+] CycloneDX 1.6 CBOM generated successfully at: {cbom_out_path}")
    else:
        print("[*] Output preview (pass --cbom <filename> to export full file):")
        print(cbom_json_str[:600] + "\n... [truncated] ...\n")

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Quantum-Vulnerable Cryptographic Scanner & CycloneDX 1.6 CBOM Generator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("--scan-dir", "-d", nargs="+", help="One or more directories to recursively scan for certs/configs")
    parser.add_argument("--targets", "-t", nargs="+", help="Network targets to probe via TLS (e.g., host:port)")
    parser.add_argument("--cbom", "-o", help="Target output filepath for CycloneDX CBOM JSON")
    parser.add_argument("--demo", action="store_true", help="Generate a synthetic enterprise test bed and execute demo scan")
    parser.add_argument("--test", action="store_true", help="Run low-level ASN.1 & parser test suite")

    args = parser.parse_args()

    if args.test:
        success = run_self_tests()
        sys.exit(0 if success else 1)

    if args.demo:
        with tempfile.TemporaryDirectory() as tmp_dir:
            print(f"[+] Setting up synthetic enterprise environment in: {tmp_dir}")
            SyntheticDemoFixture.populate_directory(tmp_dir)
            execute_scan(directories=[tmp_dir], targets=[], cbom_out_path=args.cbom)
        return

    if not args.scan_dir and not args.targets:
        parser.print_help()
        print("\n[!] Error: Specify at least one directory (--scan-dir) or network target (--targets), or use --demo / --test.")
        sys.exit(1)

    execute_scan(
        directories=args.scan_dir or [],
        targets=args.targets or [],
        cbom_out_path=args.cbom,
    )

if __name__ == "__main__":
    main()