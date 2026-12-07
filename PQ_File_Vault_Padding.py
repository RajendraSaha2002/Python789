

import json
import struct
from typing import Tuple

# Discrete padding buckets (4KB, 64KB, 1MB, 16MB, 64MB, 256MB)
BUCKET_THRESHOLDS = [
    4 * 1024,
    64 * 1024,
    1 * 1024 * 1024,
    16 * 1024 * 1024,
    64 * 1024 * 1024,
    256 * 1024 * 1024,
]


def calculate_bucket_size(raw_length: int) -> int:
    """Calculates the target padded size bucket for an unpadded payload."""
    for bucket in BUCKET_THRESHOLDS:
        if raw_length <= bucket:
            return bucket
    # For very large payloads, pad to next 64MB boundary
    overhead = 64 * 1024 * 1024
    return ((raw_length + overhead - 1) // overhead) * overhead


def pack_envelope(filename: str, payload_data: bytes) -> bytes:
    """
    Packs original metadata and payload, padded to an exact size bucket:
    [Metadata JSON Length: 4 bytes] [Metadata JSON UTF-8] [Payload Data] [Padding Bytes]
    """
    metadata = {
        "filename": filename,
        "raw_size": len(payload_data),
    }
    meta_bytes = json.dumps(metadata).encode("utf-8")
    meta_header = struct.pack(">I", len(meta_bytes)) + meta_bytes
    unpadded_envelope = meta_header + payload_data

    target_size = calculate_bucket_size(len(unpadded_envelope))
    padding_needed = target_size - len(unpadded_envelope)

    # ISO/IEC 7816-4 style boundary: 0x80 followed by zeros
    if padding_needed > 0:
        padding = b"\x80" + b"\x00" * (padding_needed - 1)
    else:
        padding = b""

    return unpadded_envelope + padding


def unpack_envelope(padded_envelope: bytes) -> Tuple[str, bytes]:
    """
    Extracts filename and payload bytes from decrypted bucket.
    """
    if len(padded_envelope) < 4:
        raise ValueError("Corrupted envelope: insufficient size")

    meta_len = struct.unpack(">I", padded_envelope[0:4])[0]
    meta_end = 4 + meta_len
    if meta_end > len(padded_envelope):
        raise ValueError("Corrupted envelope metadata length")

    meta_json = padded_envelope[4:meta_end].decode("utf-8")
    metadata = json.loads(meta_json)

    filename = metadata["filename"]
    raw_size = metadata["raw_size"]

    payload_data = padded_envelope[meta_end:meta_end + raw_size]
    return filename, payload_data