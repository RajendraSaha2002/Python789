

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import hmac
import json
import math
import random
import statistics
import struct
import sys
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Sequence


VERSION = "1.0.0"
SCHEMES = ("classical", "pq", "hybrid")
MAX_FRAME = 1_000_000
MAX_TRIALS = 100_000
MAX_MTU = 65_535
MIN_MTU = 96
MAX_TRACE_EVENTS = 100_000


class ModelError(ValueError):
    """An invalid input, frame, or simulation invariant."""


@dataclass(frozen=True)
class Suite:
    """Exchange sizes, in bytes, for a client share and server share."""

    name: str
    family: str
    client_share: int
    server_share: int
    client_cpu_ms: float
    server_cpu_ms: float
    explanation: str

    def validate(self) -> None:
        if self.family not in SCHEMES:
            raise ModelError("suite family must be classical, pq, or hybrid")
        if min(self.client_share, self.server_share) < 1:
            raise ModelError("suite shares must have positive byte lengths")
        if not all(math.isfinite(value) and value >= 0
                   for value in (self.client_cpu_ms, self.server_cpu_ms)):
            raise ModelError("CPU costs must be nonnegative")


SUITES: dict[str, Suite] = {
    "x25519": Suite(
        "x25519", "classical", 32, 32, .12, .12,
        "32-byte X25519 shares; simulated, not actual elliptic curve operations",
    ),
    "mlkem512": Suite(
        "mlkem512", "pq", 800, 768, .45, .55,
        "FIPS 203 ML-KEM-512 public key and ciphertext lengths",
    ),
    "mlkem768": Suite(
        "mlkem768", "pq", 1184, 1088, .60, .75,
        "FIPS 203 ML-KEM-768 public key and ciphertext lengths",
    ),
    "mlkem1024": Suite(
        "mlkem1024", "pq", 1568, 1568, .85, 1.0,
        "FIPS 203 ML-KEM-1024 public key and ciphertext lengths",
    ),
    "x25519_mlkem512": Suite(
        "x25519_mlkem512", "hybrid", 832, 800, .57, .67,
        "hypothetical X25519 + ML-KEM-512; sum of constituent shares",
    ),
    "x25519_mlkem768": Suite(
        "x25519_mlkem768", "hybrid", 1216, 1120, .72, .87,
        "X25519MLKEM768 client/server share lengths in RFC 10024",
    ),
    "x25519_mlkem1024": Suite(
        "x25519_mlkem1024", "hybrid", 1600, 1600, .97, 1.12,
        "hypothetical X25519 + ML-KEM-1024; sum of constituent shares",
    ),
}


@dataclass(frozen=True)
class NetworkProfile:
    """Illustrative virtual link, including both delay and metered bytes."""

    name: str
    mtu: int
    rtt_ms: float
    jitter_ms: float
    loss: float
    bandwidth_kbps: float
    ip_header: int = 20
    transport_header: int = 8
    fragment_header: int = 12
    timeout_ms: float = 0.0
    max_retries: int = 3
    burst_gap_ms: float = 0.0
    description: str = ""

    def validate(self) -> None:
        if not MIN_MTU <= self.mtu <= MAX_MTU:
            raise ModelError(f"MTU must be in [{MIN_MTU}, {MAX_MTU}]")
        if self.mtu <= self.header_bytes + 8:
            raise ModelError("MTU too small for headers and a useful payload")
        if not math.isfinite(self.loss) or not 0 <= self.loss <= 1:
            raise ModelError("loss must be a fraction between 0 and 1")
        if not all(math.isfinite(value) and value > 0
                   for value in (self.rtt_ms, self.bandwidth_kbps)):
            raise ModelError("RTT and bandwidth must be positive")
        if not all(math.isfinite(value) and value >= 0 for value in
                   (self.jitter_ms, self.timeout_ms, self.burst_gap_ms)):
            raise ModelError("jitter, timeout, and burst gap cannot be negative")
        if not 0 <= self.max_retries <= 100:
            raise ModelError("max_retries must be in [0, 100]")

    @property
    def header_bytes(self) -> int:
        return self.ip_header + self.transport_header + self.fragment_header

    @property
    def payload_mtu(self) -> int:
        return self.mtu - self.header_bytes

    @property
    def effective_timeout_ms(self) -> float:
        if self.timeout_ms:
            return self.timeout_ms
        # Deliberately longer than a nominal one-way delivery, plus jitter.
        return max(100.0, self.rtt_ms * 1.5 + 4 * self.jitter_ms)


PROFILES: dict[str, NetworkProfile] = {
    "mobile": NetworkProfile(
        "mobile", 1280, 75, 15, .02, 12_000,
        timeout_ms=210, max_retries=3, burst_gap_ms=.15,
        description="illustrative cellular path; moderate RTT and independent loss",
    ),
    "satellite": NetworkProfile(
        "satellite", 1280, 620, 45, .015, 2_000,
        timeout_ms=1_450, max_retries=3, burst_gap_ms=1,
        description="illustrative long RTT satellite path; no claim of real service metrics",
    ),
    "iot": NetworkProfile(
        "iot", 256, 180, 28, .05, 120,
        timeout_ms=520, max_retries=4, burst_gap_ms=3,
        description="illustrative constrained datagram link; small MTU and low throughput",
    ),
}


@dataclass(frozen=True)
class Scenario:
    """Policy and assumptions for one handshake experiment."""

    suite: str = "x25519_mlkem768"
    profile: NetworkProfile = field(default_factory=lambda: PROFILES["mobile"])
    offered: tuple[str, ...] = ()
    server_supported: tuple[str, ...] = ()
    transcript_auth: bool = True
    attacker: bool = False
    require_pq: bool = False
    seed: int = 2026
    base_client_hello: int = 220
    base_server_hello: int = 500
    finish_bytes: int = 48
    daily_handshakes: int = 1000

    def validate(self) -> None:
        if self.suite not in SUITES:
            raise ModelError(f"unknown suite: {self.suite}")
        self.profile.validate()
        if len(self.offered) != len(set(self.offered)):
            raise ModelError("client offers have duplicates")
        if len(self.server_supported) != len(set(self.server_supported)):
            raise ModelError("server supported suites have duplicates")
        for item in (*self.offered, *self.server_supported):
            if item not in SUITES:
                raise ModelError(f"unknown offered or supported suite: {item}")
        if self.suite not in self.client_offers:
            raise ModelError("requested suite must be in the client offers")
        if not 0 <= self.seed < 2**63:
            raise ModelError("seed must be in [0, 2^63)")
        if min(self.base_client_hello, self.base_server_hello, self.finish_bytes) < 16:
            raise ModelError("base message sizes must be at least 16 bytes")
        if self.daily_handshakes < 0:
            raise ModelError("daily handshakes must not be negative")

    @property
    def client_offers(self) -> tuple[str, ...]:
        return self.offered or (self.suite,)

    @property
    def server_suites(self) -> tuple[str, ...]:
        return self.server_supported or tuple(SUITES)


def stable_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")


def padded_bytes(label: bytes, length: int) -> bytes:
    """Deterministic synthetic key share bytes; NEVER cryptographic keys."""
    if length < 0 or length > MAX_FRAME:
        raise ModelError("invalid padding size")
    seed = hashlib.sha256(label).digest()
    return (seed * ((length + len(seed) - 1) // len(seed)))[:length]


@dataclass(frozen=True)
class Message:
    kind: str
    fields: Mapping[str, Any]
    body: bytes = b""

    def encode(self) -> bytes:
        meta = stable_json({"kind": self.kind, "fields": self.fields,
                            "body_length": len(self.body)})
        if len(meta) > 65535:
            raise ModelError("message metadata is too large")
        content = struct.pack("!H", len(meta)) + meta + self.body
        if len(content) > MAX_FRAME:
            raise ModelError("message exceeds maximum frame length")
        return struct.pack("!I", len(content)) + content

    @classmethod
    def decode_many(cls, data: bytes) -> list[Message]:
        result: list[Message] = []
        offset = 0
        while offset < len(data):
            if len(data) - offset < 6:
                raise ModelError("truncated message frame")
            length = struct.unpack_from("!I", data, offset)[0]
            if length > MAX_FRAME or length < 2 or offset + 4 + length > len(data):
                raise ModelError("invalid or truncated frame length")
            start = offset + 4
            meta_len = struct.unpack_from("!H", data, start)[0]
            if meta_len > length - 2:
                raise ModelError("invalid metadata length")
            meta = json.loads(data[start + 2:start + 2 + meta_len])
            body = data[start + 2 + meta_len:offset + 4 + length]
            if not isinstance(meta, dict) or not isinstance(meta.get("fields"), dict):
                raise ModelError("invalid message metadata")
            if meta.get("body_length") != len(body):
                raise ModelError("message body size mismatch")
            kind = meta.get("kind")
            if not isinstance(kind, str):
                raise ModelError("invalid message kind")
            result.append(cls(kind, meta["fields"], body))
            offset += 4 + length
        return result


def transcript_digest(messages: Sequence[Message]) -> bytes:
    """Canonical framed bytes, including message type and lengths."""
    digest = hashlib.sha256()
    for item in messages:
        digest.update(item.encode())
    return digest.digest()


def synthetic_finished_key(client_nonce: str, server_nonce: str,
                           suite_name: str) -> bytes:
    """Shared deterministic demonstration value; no real key agreement."""
    material = stable_json([client_nonce, server_nonce, suite_name])
    return hashlib.sha256(b"SIMULATION ONLY" + material).digest()


def finished_tag(key: bytes, messages: Sequence[Message]) -> str:
    return hmac.new(key, transcript_digest(messages), hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Fragment:
    flight: str
    number: int
    total: int
    payload: bytes


def fragment_bytes(data: bytes, flight: str, payload_mtu: int) -> list[Fragment]:
    if payload_mtu < 1:
        raise ModelError("invalid payload MTU")
    total = max(1, math.ceil(len(data) / payload_mtu))
    return [Fragment(flight, i, total,
                     data[i * payload_mtu:(i + 1) * payload_mtu])
            for i in range(total)]


def reassemble(fragments: Sequence[Fragment], expected: int) -> bytes:
    if len(fragments) != expected:
        raise ModelError("missing fragments")
    if {f.number for f in fragments} != set(range(expected)):
        raise ModelError("duplicate or missing fragment")
    if any(f.total != expected for f in fragments):
        raise ModelError("inconsistent fragment counts")
    ordered = sorted(fragments, key=lambda f: f.number)
    return b"".join(f.payload for f in ordered)


@dataclass
class Counters:
    sent_packets: int = 0
    lost_packets: int = 0
    received_packets: int = 0
    transmitted_bytes: int = 0
    payload_bytes: int = 0
    retransmitted_packets: int = 0
    retry_flights: int = 0
    client_to_server_bytes: int = 0
    server_to_client_bytes: int = 0
    largest_flight_fragments: int = 0
    largest_flight_bytes: int = 0

    def merge(self, other: Counters) -> None:
        for name in self.__dataclass_fields__:
            setattr(self, name, getattr(self, name) + getattr(other, name))


@dataclass(frozen=True)
class TraceEvent:
    time_ms: float
    flight: str
    event: str
    detail: str


@dataclass
class Delivery:
    arrived: bool
    data: bytes
    finish_ms: float
    attempts: int
    bytes_sent: int
    fragments: int


class VirtualLink:
    """Datagram link with asynchronous scheduling and deterministic virtual time.

    Each packet crosses one hop with a one-way propagation delay and a
    serialization delay. Packet delivery coroutines yield to asyncio rather
    than sleeping for virtual milliseconds. If any fragment is missing,
    the complete flight is retransmitted after a timeout. No congestion
    control, correlated failures, path discovery or real socket is modeled.
    """

    def __init__(self, profile: NetworkProfile, rng: random.Random,
                 trace: list[TraceEvent] | None = None):
        profile.validate()
        self.profile = profile
        self.rng = rng
        self.trace = trace
        self.count = Counters()

    def record(self, at: float, flight: str, event: str, detail: str) -> None:
        if self.trace is not None and len(self.trace) < MAX_TRACE_EVENTS:
            self.trace.append(TraceEvent(round(at, 3), flight, event, detail))

    async def _one_packet(self, fragment: Fragment, attempt: int,
                          send_at: float, direction: str) -> tuple[Fragment | None, float]:
        await asyncio.sleep(0)
        profile = self.profile
        packet_bytes = len(fragment.payload) + profile.header_bytes
        self.count.sent_packets += 1
        self.count.transmitted_bytes += packet_bytes
        self.count.payload_bytes += len(fragment.payload)
        if direction == "client_to_server":
            self.count.client_to_server_bytes += packet_bytes
        else:
            self.count.server_to_client_bytes += packet_bytes
        if attempt > 1:
            self.count.retransmitted_packets += 1
        self.record(send_at, fragment.flight, "send",
                    f"{direction} packet {fragment.number + 1}/{fragment.total} "
                    f"attempt={attempt} wire_bytes={packet_bytes}")
        serialization = packet_bytes * 8 / profile.bandwidth_kbps
        jitter = self.rng.uniform(-profile.jitter_ms, profile.jitter_ms)
        arrival = send_at + profile.rtt_ms / 2 + serialization + jitter
        if self.rng.random() < profile.loss:
            self.count.lost_packets += 1
            self.record(send_at, fragment.flight, "lost",
                        f"packet {fragment.number + 1}/{fragment.total} attempt={attempt}")
            return None, arrival
        self.count.received_packets += 1
        self.record(arrival, fragment.flight, "receive",
                    f"packet {fragment.number + 1}/{fragment.total} attempt={attempt}")
        return fragment, arrival

    async def send_flight(self, data: bytes, name: str, direction: str,
                          start_ms: float) -> Delivery:
        if direction not in ("client_to_server", "server_to_client"):
            raise ModelError("invalid direction")
        fragments = fragment_bytes(data, name, self.profile.payload_mtu)
        self.count.largest_flight_fragments = max(
            self.count.largest_flight_fragments, len(fragments))
        self.count.largest_flight_bytes = max(self.count.largest_flight_bytes,
                                              len(data))
        start = start_ms
        for attempt in range(1, self.profile.max_retries + 2):
            if attempt > 1:
                self.count.retry_flights += 1
            # Stable task creation order gives deterministic RNG consumption.
            tasks = [self._one_packet(
                frag, attempt, start + i * self.profile.burst_gap_ms, direction)
                for i, frag in enumerate(fragments)]
            delivered = await asyncio.gather(*tasks)
            received = [part for part, _ in delivered if part is not None]
            arrivals = [arrival for part, arrival in delivered if part is not None]
            if len(received) == len(fragments):
                complete = max(arrivals)
                reconstructed = reassemble(received, len(fragments))
                self.record(complete, name, "reassembled",
                            f"{len(data)} bytes in {len(fragments)} packets")
                return Delivery(True, reconstructed, complete, attempt,
                                self.count.transmitted_bytes, len(fragments))
            # A missing fragment is detected by a timeout in this toy
            # reliable-datagram model, rather than adding an intrinsic RTT.
            # Do not retry before the last packet could have arrived when
            # low throughput or burst spacing exceeds the nominal timeout.
            last_possible_arrival = max(arrival for _, arrival in delivered)
            start = max(start + self.profile.effective_timeout_ms,
                        last_possible_arrival)
            self.record(start, name, "timeout",
                        f"attempt={attempt} missing={len(fragments) - len(received)}")
        return Delivery(False, b"", start, self.profile.max_retries + 1,
                        self.count.transmitted_bytes, len(fragments))


class StripPQAttacker:
    """In-path, deliberately limited ClientHello downgrade actor."""

    def mutate(self, client_hello: Message) -> Message:
        if client_hello.kind != "client_hello":
            raise ModelError("downgrade attacker expected ClientHello")
        offers = client_hello.fields.get("offers", [])
        if not isinstance(offers, list):
            raise ModelError("invalid offer list")
        remaining = [name for name in offers
                     if name in SUITES and SUITES[name].family == "classical"]
        fields = dict(client_hello.fields)
        fields["offers"] = remaining
        fields["share_lengths"] = {name: SUITES[name].client_share
                                    for name in remaining}
        # Remove PQ share bytes and reconstruct a plausible smaller hello.
        original_sizes = client_hello.fields.get("share_lengths", {})
        before = sum(original_sizes.values()) if isinstance(original_sizes, dict) else 0
        after = sum(fields["share_lengths"].values())
        base = max(0, len(client_hello.body) - before)
        body = padded_bytes(b"attacker modified client hello", base + after)
        return Message("client_hello", fields, body)


def build_client_hello(scenario: Scenario, nonce: str) -> Message:
    shares = {name: SUITES[name].client_share for name in scenario.client_offers}
    fields = {"offers": list(scenario.client_offers), "share_lengths": shares,
              "nonce": nonce, "protocol": "synthetic-tls-like-v1"}
    size = scenario.base_client_hello + sum(shares.values())
    return Message("client_hello", fields,
                   padded_bytes(stable_json(["client", nonce]), size))


def select_suite(offered: Sequence[str], supported: Sequence[str]) -> str | None:
    """Server honors client preference order, after intersecting its suites."""
    return next((name for name in offered if name in supported), None)


def build_server_hello(scenario: Scenario, suite_name: str,
                       nonce: str) -> Message:
    suite = SUITES[suite_name]
    return Message("server_hello", {"selected": suite_name, "nonce": nonce},
                   padded_bytes(stable_json(["server", nonce, suite_name]),
                                scenario.base_server_hello + suite.server_share))


def make_finished(kind: str, key: bytes, transcript: Sequence[Message],
                  size: int) -> Message:
    tag = finished_tag(key, transcript)
    return Message(kind, {"tag": tag}, padded_bytes(kind.encode() + key, size))


def seed_for(base: int, profile: str, suite: str, trial: int) -> int:
    """Independent stream for each suite/profile/trial; reproducible runs."""
    data = stable_json([base, profile, suite, trial])
    return int.from_bytes(hashlib.sha256(data).digest()[:8], "big")


@dataclass
class HandshakeResult:
    suite_requested: str
    suite_selected: str | None
    profile: str
    success: bool
    reason: str
    attacked: bool
    transcript_auth: bool
    downgrade_succeeded: bool
    latency_ms: float
    client_verified_ms: float | None
    counters: Counters
    wire_hello_bytes: int
    wire_server_flight_bytes: int
    wire_client_finished_bytes: int
    trace: list[TraceEvent] = field(default_factory=list)

    def as_dict(self, include_trace: bool = False) -> dict[str, Any]:
        result = asdict(self)
        if not include_trace:
            result.pop("trace", None)
        return result


async def handshake(scenario: Scenario, trial: int = 0,
                    trace: bool = False) -> HandshakeResult:
    """Simulate one negotiation, two Finished checks and three flights.

    ServerHello and ServerFinished share one network flight. The endpoint
    completion time includes client Finished arriving at the server.
    client_verified_ms is the earlier time at which the client checks the
    server's authenticated transcript. There is no certificate exchange,
    0-RTT, HelloRetryRequest, IKE, TLS record implementation, or real KEM.
    """
    scenario.validate()
    rng = random.Random(seed_for(scenario.seed, scenario.profile.name,
                                 scenario.suite, trial))
    events: list[TraceEvent] | None = [] if trace else None
    link = VirtualLink(scenario.profile, rng, events)
    now = 0.0
    original = build_client_hello(scenario, f"C{trial:08x}")
    wire_hello = StripPQAttacker().mutate(original) if scenario.attacker else original
    if scenario.attacker:
        link.record(now, "client_hello", "attack",
                    "stripped PQ suites and their synthetic shares")
    ch_bytes = len(wire_hello.encode())
    server_bytes = 0
    finish_bytes = 0
    selected: str | None = None
    verified: float | None = None

    def result(success: bool, reason: str) -> HandshakeResult:
        downgrade = (success and scenario.attacker and
                     SUITES[scenario.suite].family != "classical" and
                     selected is not None and SUITES[selected].family == "classical")
        return HandshakeResult(
            scenario.suite, selected, scenario.profile.name, success, reason,
            scenario.attacker, scenario.transcript_auth, bool(downgrade),
            round(now, 3), None if verified is None else round(verified, 3),
            link.count, ch_bytes, server_bytes, finish_bytes,
            sorted(events or [], key=lambda item: item.time_ms),
        )

    client = [original]
    delivery = await link.send_flight(wire_hello.encode(), "client_hello",
                                      "client_to_server", now)
    now = delivery.finish_ms
    if not delivery.arrived:
        return result(False, "client_hello_exhausted_retries")
    got = Message.decode_many(delivery.data)
    if len(got) != 1 or got[0].kind != "client_hello":
        return result(False, "invalid_client_hello")
    server = [got[0]]
    offers = got[0].fields.get("offers", [])
    if not isinstance(offers, list):
        return result(False, "invalid_client_offers")
    selected = select_suite(offers, scenario.server_suites)
    if selected is None:
        return result(False, "no_shared_suite")
    if scenario.require_pq and SUITES[selected].family == "classical":
        return result(False, "pq_required_by_policy")
    if selected not in scenario.client_offers:
        return result(False, "server_selected_unoffered_suite")

    now += SUITES[selected].server_cpu_ms
    server_hello = build_server_hello(scenario, selected, f"S{trial:08x}")
    server.append(server_hello)
    key = synthetic_finished_key(str(original.fields["nonce"]),
                                 str(server_hello.fields["nonce"]), selected)
    server_finish = make_finished("server_finished", key, server,
                                  scenario.finish_bytes)
    server.extend([server_finish])
    server_flight = server_hello.encode() + server_finish.encode()
    server_bytes = len(server_flight)
    delivery = await link.send_flight(server_flight, "server_flight",
                                      "server_to_client", now)
    now = delivery.finish_ms
    if not delivery.arrived:
        return result(False, "server_flight_exhausted_retries")
    received = Message.decode_many(delivery.data)
    if len(received) != 2 or [m.kind for m in received] != [
            "server_hello", "server_finished"]:
        return result(False, "invalid_server_flight")
    selected_wire = received[0].fields.get("selected")
    if selected_wire not in scenario.client_offers:
        return result(False, "client_rejected_selected_suite")
    if scenario.require_pq and SUITES[selected_wire].family == "classical":
        return result(False, "client_pq_required_by_policy")
    client.extend(received[:1])
    now += SUITES[selected_wire].client_cpu_ms
    if scenario.transcript_auth:
        expected = finished_tag(key, client)
        offered_tag = received[1].fields.get("tag", "")
        if not isinstance(offered_tag, str) or not hmac.compare_digest(
                expected, offered_tag):
            link.record(now, "server_finished", "reject",
                        "authenticated handshake transcript differs")
            return result(False, "transcript_mismatch_downgrade_detected")
    client.extend(received[1:])
    verified = now
    link.record(now, "server_finished", "verified",
                "server transcript authentication passed" if scenario.transcript_auth
                else "insecure demonstration: skipped transcript verification")

    client_finish = make_finished("client_finished", key, client,
                                  scenario.finish_bytes)
    finish_bytes = len(client_finish.encode())
    delivery = await link.send_flight(client_finish.encode(), "client_finished",
                                      "client_to_server", now)
    now = delivery.finish_ms
    if not delivery.arrived:
        return result(False, "client_finished_exhausted_retries")
    got = Message.decode_many(delivery.data)
    if len(got) != 1 or got[0].kind != "client_finished":
        return result(False, "invalid_client_finished")
    if scenario.transcript_auth:
        expected = finished_tag(key, server)
        if not hmac.compare_digest(expected, str(got[0].fields.get("tag", ""))):
            return result(False, "client_finished_transcript_mismatch")
    link.record(now, "client_finished", "complete", f"selected={selected}")
    return result(True, "ok")


def percentile(values: Sequence[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = (len(ordered) - 1) * pct / 100
    lower = math.floor(rank)
    higher = math.ceil(rank)
    return ordered[lower] + (ordered[higher] - ordered[lower]) * (rank - lower)


@dataclass
class Summary:
    requested_suite: str
    profile: str
    trials: int
    successes: int
    success_rate: float
    downgrade_successes: int
    mean_latency_ms: float | None
    p50_latency_ms: float | None
    p95_latency_ms: float | None
    p99_latency_ms: float | None
    mean_wire_bytes: float
    mean_packets: float
    mean_lost_packets: float
    mean_retry_flights: float
    mean_client_bytes: float
    mean_server_bytes: float
    daily_wire_mib: float
    reason_counts: dict[str, int]
    selected_counts: dict[str, int]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def summarize(results: Sequence[HandshakeResult], daily_handshakes: int) -> Summary:
    if not results:
        raise ModelError("cannot summarize an empty experiment")
    completed = [r.latency_ms for r in results if r.success]
    count = len(results)
    avg = lambda values: statistics.fmean(values)
    reasons: dict[str, int] = {}
    selected: dict[str, int] = {}
    for result in results:
        reasons[result.reason] = reasons.get(result.reason, 0) + 1
        name = result.suite_selected or "none"
        selected[name] = selected.get(name, 0) + 1
    wire = avg([r.counters.transmitted_bytes for r in results])
    return Summary(
        results[0].suite_requested, results[0].profile, count,
        len(completed), len(completed) / count,
        sum(r.downgrade_succeeded for r in results),
        round(avg(completed), 3) if completed else None,
        round(percentile(completed, 50), 3) if completed else None,
        round(percentile(completed, 95), 3) if completed else None,
        round(percentile(completed, 99), 3) if completed else None,
        round(wire, 3),
        round(avg([r.counters.sent_packets for r in results]), 3),
        round(avg([r.counters.lost_packets for r in results]), 3),
        round(avg([r.counters.retry_flights for r in results]), 3),
        round(avg([r.counters.client_to_server_bytes for r in results]), 3),
        round(avg([r.counters.server_to_client_bytes for r in results]), 3),
        round(wire * daily_handshakes / (1024 * 1024), 3),
        reasons, selected,
    )


async def run_trials(scenario: Scenario, trials: int,
                     concurrency: int = 100) -> tuple[Summary, list[HandshakeResult]]:
    if not 1 <= trials <= MAX_TRIALS:
        raise ModelError(f"trials must be in [1, {MAX_TRIALS}]")
    if not 1 <= concurrency <= 1000:
        raise ModelError("concurrency must be in [1, 1000]")
    scenario.validate()
    semaphore = asyncio.Semaphore(concurrency)

    async def one(index: int) -> HandshakeResult:
        async with semaphore:
            return await handshake(scenario, index)

    # Consume in bounded batches: large studies do not retain thousands of
    # pending coroutine objects at the same time.
    output: list[HandshakeResult] = []
    for start in range(0, trials, concurrency):
        stop = min(start + concurrency, trials)
        output.extend(await asyncio.gather(*(one(i) for i in range(start, stop))))
    return summarize(output, scenario.daily_handshakes), output


def pretty_ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.2f}"


def render_table(rows: Sequence[Sequence[str]]) -> str:
    if not rows:
        return ""
    widths = [max(len(str(row[col])) for row in rows) for col in range(len(rows[0]))]
    out = []
    for i, row in enumerate(rows):
        out.append("  ".join(str(value).ljust(widths[j]) for j, value in enumerate(row)))
        if i == 0:
            out.append("  ".join("-" * width for width in widths))
    return "\n".join(out)


def print_summary(summary: Summary) -> None:
    print(render_table([
        ("profile", "suite", "success", "mean ms", "p95 ms", "wire B",
         "pkts", "retries", "MiB/day"),
        (summary.profile, summary.requested_suite,
         f"{100 * summary.success_rate:.1f}%",
         pretty_ms(summary.mean_latency_ms),
         pretty_ms(summary.p95_latency_ms),
         f"{summary.mean_wire_bytes:,.0f}", f"{summary.mean_packets:.1f}",
         f"{summary.mean_retry_flights:.2f}",
         f"{summary.daily_wire_mib:.2f}"),
    ]))
    print("  outcomes:", json.dumps(summary.reason_counts, sort_keys=True))
    print("  selected:", json.dumps(summary.selected_counts, sort_keys=True))


def print_comparison(rows: Sequence[Summary]) -> None:
    table = [("profile", "suite", "success", "mean ms", "p95 ms",
              "wire B", "pkts", "MiB/day")]
    for item in rows:
        table.append((item.profile, item.requested_suite,
                      f"{100 * item.success_rate:.1f}%",
                      pretty_ms(item.mean_latency_ms),
                      pretty_ms(item.p95_latency_ms),
                      f"{item.mean_wire_bytes:,.0f}",
                      f"{item.mean_packets:.1f}",
                      f"{item.daily_wire_mib:.2f}"))
    print(render_table(table))


def print_overhead(rows: Sequence[Summary]) -> None:
    baselines = {row.profile: row for row in rows
                 if row.requested_suite == "x25519"}
    table = [("profile", "suite", "extra B/handshake", "extra MiB/day",
              "mean latency delta ms")]
    for row in rows:
        base = baselines.get(row.profile)
        if base is None:
            continue
        delta = (row.mean_latency_ms - base.mean_latency_ms
                 if row.mean_latency_ms is not None and
                 base.mean_latency_ms is not None else None)
        table.append((row.profile, row.requested_suite,
                      f"{row.mean_wire_bytes - base.mean_wire_bytes:+,.0f}",
                      f"{row.daily_wire_mib - base.daily_wire_mib:+.2f}",
                      "n/a" if delta is None else f"{delta:+,.2f}"))
    print("\nOverhead relative to x25519 (failed trials' traffic included):")
    print(render_table(table))
    print("Latency is averaged over successful trials only; compare success rates too.")


def print_trace(result: HandshakeResult) -> None:
    print("\nPacket and protocol event trace (virtual ms):")
    for event in result.trace:
        print(f"  {event.time_ms:9.3f}  {event.flight:18} "
              f"{event.event:12} {event.detail}")


@dataclass(frozen=True)
class FlightEstimate:
    """Elementary independent-loss estimate for one complete flight."""

    name: str
    message_bytes: int
    packets: int
    wire_bytes_per_attempt: int
    per_attempt_success: float
    eventual_success: float
    expected_attempts: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def approximate_flight(name: str, payload: bytes,
                       profile: NetworkProfile) -> FlightEstimate:
    """Closed-form reliability calculation for whole-flight retries.

    If packets are independent and a flight has n fragments, the chance
    of all arriving in one attempt is (1-loss)^n. Over r+1 attempts,
    P(success) = 1-(1-q)^(r+1), and the number of attempts spent on that
    flight has expectation sum_{i=0}^r (1-q)^i. This calculation omits
    jitter, timer behavior, and cross-flight correlations by design.
    """
    chunks = fragment_bytes(payload, name, profile.payload_mtu)
    q = (1 - profile.loss) ** len(chunks)
    attempts = profile.max_retries + 1
    ultimate = 1 - (1 - q) ** attempts
    expected = sum((1 - q) ** index for index in range(attempts))
    wire = len(payload) + len(chunks) * profile.header_bytes
    return FlightEstimate(name, len(payload), len(chunks), wire,
                          q, ultimate, expected)


def estimate_scenario(scenario: Scenario) -> dict[str, Any]:
    """Estimate success and bytes for an unmodified preferred-suite path.

    The estimated byte total includes the probability of reaching each
    flight. It is therefore comparable with the simulation's mean traffic
    even when some trials stop before ServerHello or client Finished.
    """
    scenario.validate()
    name = scenario.suite
    client_hello = build_client_hello(scenario, "C00000000")
    server_hello = build_server_hello(scenario, name, "S00000000")
    key = synthetic_finished_key("C00000000", "S00000000", name)
    server_finished = make_finished(
        "server_finished", key, [client_hello, server_hello],
        scenario.finish_bytes)
    client_finished = make_finished(
        "client_finished", key,
        [client_hello, server_hello, server_finished], scenario.finish_bytes)
    flights = [
        approximate_flight("client_hello", client_hello.encode(), scenario.profile),
        approximate_flight("server_flight", server_hello.encode() +
                           server_finished.encode(), scenario.profile),
        approximate_flight("client_finished", client_finished.encode(),
                           scenario.profile),
    ]
    probability_reached = 1.0
    expected_bytes = 0.0
    expected_packets = 0.0
    for flight in flights:
        expected_bytes += probability_reached * flight.expected_attempts * (
            flight.wire_bytes_per_attempt)
        expected_packets += probability_reached * flight.expected_attempts * (
            flight.packets)
        probability_reached *= flight.eventual_success
    return {
        "suite": scenario.suite,
        "profile": scenario.profile.name,
        "flights": [flight.as_dict() for flight in flights],
        "estimated_success_rate": probability_reached,
        "estimated_mean_wire_bytes": expected_bytes,
        "estimated_mean_packets": expected_packets,
        "daily_estimated_wire_mib": expected_bytes *
        scenario.daily_handshakes / (1024 * 1024),
    }


def wilson_interval(successes: int, trials: int,
                    z: float = 1.96) -> tuple[float, float]:
    """Approximate 95% binomial interval, useful for small Monte Carlo runs."""
    if not 0 <= successes <= trials or trials < 1:
        raise ModelError("invalid successes or trial count")
    p = successes / trials
    denominator = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / denominator
    halfwidth = z * math.sqrt(
        p * (1 - p) / trials + z * z / (4 * trials * trials)) / denominator
    return max(0.0, center - halfwidth), min(1.0, center + halfwidth)


def print_estimate(estimate: Mapping[str, Any]) -> None:
    print(f"Independent-loss estimate for {estimate['suite']} / "
          f"{estimate['profile']}:")
    rows = [("flight", "bytes", "packets", "P(one attempt)",
             "P(eventual)", "mean attempts")]
    for flight in estimate["flights"]:
        rows.append((flight["name"], str(flight["message_bytes"]),
                     str(flight["packets"]),
                     f"{flight['per_attempt_success']:.4f}",
                     f"{flight['eventual_success']:.4f}",
                     f"{flight['expected_attempts']:.3f}"))
    print(render_table(rows))
    print(f"  predicted success: {estimate['estimated_success_rate']:.2%}")
    print(f"  predicted traffic: {estimate['estimated_mean_wire_bytes']:,.1f} "
          "wire bytes per attempted handshake")


async def command_theory(args: argparse.Namespace) -> None:
    scenario = scenario_from_args(args)
    if scenario.attacker:
        raise ModelError("theory command analyzes unmodified handshakes only")
    estimate = estimate_scenario(scenario)
    print_estimate(estimate)
    if args.trials:
        actual, _ = await run_trials(scenario, args.trials, args.concurrency)
        lower, upper = wilson_interval(actual.successes, actual.trials)
        print(f"\nMonte Carlo ({args.trials} trials): "
              f"success={actual.success_rate:.2%}, "
              f"approx. 95% Wilson [{lower:.2%}, {upper:.2%}]")
        print(f"  observed traffic: {actual.mean_wire_bytes:,.1f} "
              "wire bytes per attempted handshake")
    else:
        actual = None
    if args.json:
        write_json(args.json, {"version": VERSION, "estimate": estimate,
                               "observed": actual.as_dict() if actual else None})


def parse_numeric_list(raw: str, kind: type, field_name: str) -> list[Any]:
    try:
        values = [kind(part.strip()) for part in raw.split(",")]
    except ValueError as exc:
        raise ModelError(f"invalid number in {field_name}") from exc
    if not values or len(values) > 30:
        raise ModelError(f"{field_name} requires 1-30 values")
    if len(values) != len(set(values)):
        raise ModelError(f"{field_name} contains duplicates")
    return values


async def command_sweep(args: argparse.Namespace) -> None:
    """Study a grid of MTU/loss points and compare real packet outcomes."""
    mtus = parse_numeric_list(args.mtus, int, "MTUs")
    losses = parse_numeric_list(args.losses, float, "losses")
    if len(mtus) * len(losses) > 120:
        raise ModelError("sweep permits no more than 120 combinations")
    baseline = scenario_from_args(args)
    rows = [("MTU", "loss", "packets", "success", "p95 ms",
             "mean wire B", "estimate success")]
    records = []
    for mtu in mtus:
        for loss in losses:
            profile = replace(baseline.profile, mtu=mtu, loss=loss)
            profile.validate()
            scenario = replace(baseline, profile=profile)
            predicted = estimate_scenario(scenario)
            measured, _ = await run_trials(scenario, args.trials, args.concurrency)
            rows.append((str(mtu), f"{loss:.1%}",
                         f"{measured.mean_packets:.1f}",
                         f"{measured.success_rate:.1%}",
                         pretty_ms(measured.p95_latency_ms),
                         f"{measured.mean_wire_bytes:,.0f}",
                         f"{predicted['estimated_success_rate']:.1%}"))
            records.append({"mtu": mtu, "loss": loss,
                            "summary": measured.as_dict(),
                            "estimate": predicted})
    print(f"Sweep for {baseline.suite} / {baseline.profile.name} "
          f"({args.trials} seeded trials per grid point)")
    print(render_table(rows))
    print("Predictions assume independent packet loss and whole-flight retries.")
    if args.json:
        write_json(args.json, {"version": VERSION, "sweep": records})
    if args.csv:
        # Export each grid point as a scalar row with its parameters.
        target = Path(args.csv).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="") as file:
            sample = records[0]["summary"]
            columns = [key for key, value in sample.items()
                       if not isinstance(value, dict)]
            writer = csv.DictWriter(file, fieldnames=["mtu", "loss"] + columns)
            writer.writeheader()
            for record in records:
                scalar = {key: record["summary"][key] for key in columns}
                writer.writerow({"mtu": record["mtu"],
                                 "loss": record["loss"], **scalar})
        print(f"CSV: {target.resolve()}")


def command_catalog() -> None:
    print("Exchange catalog (share bytes, excluding other protocol bytes):")
    table = [("suite", "family", "client B", "server B", "description")]
    for suite in SUITES.values():
        table.append((suite.name, suite.family, str(suite.client_share),
                      str(suite.server_share), suite.explanation))
    print(render_table(table))
    print("\nIllustrative network presets:")
    table = [("profile", "MTU", "RTT ms", "loss", "kbps", "timeout ms")]
    for profile in PROFILES.values():
        table.append((profile.name, str(profile.mtu), str(profile.rtt_ms),
                      f"{profile.loss:.1%}", str(profile.bandwidth_kbps),
                      str(profile.effective_timeout_ms)))
    print(render_table(table))


def profile_override(args: argparse.Namespace, name: str) -> NetworkProfile:
    profile = PROFILES[name]
    changes: dict[str, Any] = {}
    for key in ("mtu", "rtt_ms", "jitter_ms", "loss", "bandwidth_kbps",
                "timeout_ms", "max_retries", "burst_gap_ms"):
        value = getattr(args, key, None)
        if value is not None:
            changes[key] = value
    profile = replace(profile, **changes)
    profile.validate()
    return profile


def scenario_from_args(args: argparse.Namespace,
                       profile_name: str | None = None,
                       suite_name: str | None = None) -> Scenario:
    selected = suite_name or getattr(args, "suite", "x25519_mlkem768")
    profile = profile_override(args, profile_name or args.profile)
    offered_arg = getattr(args, "offers", None)
    offered = tuple(offered_arg.split(",")) if offered_arg else ()
    supported_arg = getattr(args, "server_suites", None)
    supported = tuple(supported_arg.split(",")) if supported_arg else ()
    scenario = Scenario(
        suite=selected, profile=profile, offered=offered,
        server_supported=supported,
        transcript_auth=not getattr(args, "insecure", False),
        attacker=getattr(args, "attacker", False),
        require_pq=getattr(args, "require_pq", False),
        seed=args.seed, daily_handshakes=args.daily_handshakes,
        base_client_hello=args.client_base,
        base_server_hello=args.server_base,
        finish_bytes=args.finish_size,
    )
    scenario.validate()
    return scenario


def write_json(path: str, value: Any) -> None:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(f"JSON: {target.resolve()}")


def write_csv(path: str, summaries: Sequence[Summary]) -> None:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    # Only scalar metrics become columns; structured counts stay in JSON.
    sample = summaries[0].as_dict()
    columns = [key for key in sample if not isinstance(sample[key], dict)]
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for summary in summaries:
            row = summary.as_dict()
            writer.writerow({key: row[key] for key in columns})
    print(f"CSV: {target.resolve()}")


def render_markdown_report(rows: Sequence[Summary], scenarios: Sequence[Scenario],
                           title: str = "Hybrid PQ handshake study") -> str:
    """Produce a portable, human-readable report from completed experiments."""
    if len(rows) != len(scenarios) or not rows:
        raise ModelError("report needs aligned, nonempty summaries and scenarios")
    lines = [f"# {title}", "", "## Scope", "",
             "Synthetic protocol model with virtual-time asyncio packet delivery. "
             "This is an educational estimate, not a TLS/VPN implementation "
             "or measured carrier data.", "",
             f"Trials per scenario: {rows[0].trials}. "
             f"Daily handshake volume: {scenarios[0].daily_handshakes:,}.", "",
             "## Measured scenario summary", "",
             "| Profile | Exchange | Success | Mean latency (ms) | "
             "P95 latency (ms) | Mean wire B | Mean packets | MiB/day |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        lines.append("| " + " | ".join((
            row.profile, row.requested_suite, f"{row.success_rate:.1%}",
            pretty_ms(row.mean_latency_ms), pretty_ms(row.p95_latency_ms),
            f"{row.mean_wire_bytes:,.1f}", f"{row.mean_packets:.1f}",
            f"{row.daily_wire_mib:.2f}")) + " |")
    lines.extend(["", "Latency is conditional on success. Mean wire bytes "
                  "include retransmissions and failed attempts.", "",
                  "## Additional bandwidth versus classical exchange", "",
                  "| Profile | Exchange | Additional B/handshake | "
                  "Additional MiB/day |",
                  "|---|---|---:|---:|"])
    baselines = {row.profile: row for row in rows
                 if row.requested_suite == "x25519"}
    for row in rows:
        baseline = baselines.get(row.profile)
        if baseline is None:
            continue
        lines.append(f"| {row.profile} | {row.requested_suite} | "
                     f"{row.mean_wire_bytes - baseline.mean_wire_bytes:+,.1f} | "
                     f"{row.daily_wire_mib - baseline.daily_wire_mib:+.2f} |")
    if not baselines:
        lines.append("Run with x25519 among the suites for baseline comparisons.")
    lines.extend(["", "## Flight and loss analysis", ""])
    for row, scenario in zip(rows, scenarios):
        estimate = estimate_scenario(scenario)
        low, high = wilson_interval(row.successes, row.trials)
        lines.extend([
            f"### {scenario.profile.name} / {scenario.suite}", "",
            f"Observed success: {row.success_rate:.2%}; approximate 95% "
            f"Wilson interval: [{low:.2%}, {high:.2%}]. "
            f"Independent-loss prediction: "
            f"{estimate['estimated_success_rate']:.2%}.", "",
            "| Flight | Payload frame B | Fragments | "
            "One-attempt success |",
            "|---|---:|---:|---:|",
        ])
        for flight in estimate["flights"]:
            lines.append(f"| {flight['name']} | {flight['message_bytes']} | "
                         f"{flight['packets']} | "
                         f"{flight['per_attempt_success']:.2%} |")
        lines.append("")
    lines.extend([
        "## Inputs and assumptions", "",
        "| Profile | MTU B | RTT ms | Packet loss | Link kbps | "
        "Retry timeout ms | Max retries |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    seen: set[str] = set()
    for scenario in scenarios:
        profile = scenario.profile
        if profile.name in seen:
            continue
        seen.add(profile.name)
        lines.append(f"| {profile.name} | {profile.mtu} | "
                     f"{profile.rtt_ms:g} | {profile.loss:.2%} | "
                     f"{profile.bandwidth_kbps:g} | "
                     f"{profile.effective_timeout_ms:g} | "
                     f"{profile.max_retries} |")
    lines.extend([
        "", "Whole-flight retry is an intentionally simple reliability "
        "policy. Packets are lost independently. An MTU boundary increases "
        "packet count, but retransmission adds the retry delay. Synthetic "
        "CPU costs, hello sizes, transport headers and preset link values "
        "are illustrative. Keys are never created or exchanged.", "",
        "## Source standards", "",
        "- [NIST FIPS 203](https://doi.org/10.6028/NIST.FIPS.203): "
        "ML-KEM public key and ciphertext sizes.",
        "- [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024): "
        "X25519MLKEM768 combined share lengths.",
        "- [RFC 9954](https://www.rfc-editor.org/rfc/rfc9954): "
        "hybrid exchange construction.",
        "- [RFC 8446](https://www.rfc-editor.org/rfc/rfc8446): "
        "TLS 1.3 transcript and Finished authentication.", "",
    ])
    return "\n".join(lines)


def write_report(path: str, rows: Sequence[Summary],
                 scenarios: Sequence[Scenario]) -> None:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_markdown_report(rows, scenarios),
                      encoding="utf-8")
    print(f"Report: {target.resolve()}")


async def command_run(args: argparse.Namespace) -> None:
    scenario = scenario_from_args(args)
    summary, _ = await run_trials(scenario, args.trials, args.concurrency)
    print_summary(summary)
    if args.trace:
        print_trace(await handshake(scenario, 0, trace=True))
    if args.json:
        write_json(args.json, {"version": VERSION, "summary": summary.as_dict(),
                               "scenario": scenario_metadata(scenario),
                               "example_trial": (await handshake(
                                   scenario, 0, trace=True)).as_dict(True)})
    if args.csv:
        write_csv(args.csv, [summary])
    if args.report:
        write_report(args.report, [summary], [scenario])


def scenario_metadata(scenario: Scenario) -> dict[str, Any]:
    return {"suite": scenario.suite, "offers": list(scenario.client_offers),
            "server_supported": list(scenario.server_suites),
            "transcript_auth": scenario.transcript_auth,
            "attacker": scenario.attacker, "require_pq": scenario.require_pq,
            "seed": scenario.seed, "profile": asdict(scenario.profile),
            "base_client_hello": scenario.base_client_hello,
            "base_server_hello": scenario.base_server_hello,
            "finish_bytes": scenario.finish_bytes,
            "daily_handshakes": scenario.daily_handshakes}


async def command_compare(args: argparse.Namespace) -> None:
    suites = args.suites.split(",")
    if not suites or any(name not in SUITES for name in suites):
        raise ModelError("unknown name in --suites")
    profiles = list(PROFILES) if args.command in ("demo", "matrix") else [args.profile]
    rows = []
    scenarios = []
    for name in profiles:
        for suite_name in suites:
            scenario = scenario_from_args(args, name, suite_name)
            summary, _ = await run_trials(scenario, args.trials, args.concurrency)
            rows.append(summary)
            scenarios.append(scenario)
    print_comparison(rows)
    print_overhead(rows)
    if args.json:
        write_json(args.json, {"version": VERSION,
                               "assumptions": "illustrative link model, whole-flight retries",
                               "summaries": [item.as_dict() for item in rows],
                               "profiles": {k: asdict(profile_override(args, k))
                                            for k in profiles},
                               "suites": {k: asdict(SUITES[k]) for k in suites}})
    if args.csv:
        write_csv(args.csv, rows)
    if args.report:
        write_report(args.report, rows, scenarios)


async def command_attack(args: argparse.Namespace) -> None:
    print("Downgrade experiment: client offers hybrid and classical fallback.")
    print("The attacker removes the hybrid offer and its share in transit.\n")
    scenarios = [
        ("No attacker; authenticated", False, True, False),
        ("Attack; insecure demonstration", True, False, False),
        ("Attack; transcript authentication", True, True, False),
        ("Attack; local require-PQ policy", True, False, True),
    ]
    table = [("case", "outcome", "selected", "downgrade", "latency ms")]
    records = []
    for label, attacked, authenticated, require in scenarios:
        base = scenario_from_args(args, suite_name="x25519_mlkem768")
        candidate = replace(base, offered=("x25519_mlkem768", "x25519"),
                            attacker=attacked, transcript_auth=authenticated,
                            require_pq=require)
        result = await handshake(candidate, 0, trace=True)
        table.append((label, result.reason, result.suite_selected or "none",
                      "YES" if result.downgrade_succeeded else "no",
                      f"{result.latency_ms:,.2f}"))
        records.append({"case": label, "result": result.as_dict(True)})
        if args.trace:
            print(f"\n{label}")
            print_trace(result)
    print(render_table(table))
    if args.json:
        write_json(args.json, {"version": VERSION, "attack_experiment": records})


EXPLANATION = """
HYBRID PQ KEY-EXCHANGE SIMULATOR: HOW TO READ THE OUTPUT

1. Classical means one synthetic 32-byte X25519-style client and server
   share. PQ means an ML-KEM encapsulation key and ciphertext. Hybrid means
   the sizes are added. ML-KEM-768 uses 1184 + 1088 bytes; the X25519 +
   ML-KEM-768 hybrid uses 1216 + 1120 bytes. These are share lengths, not
   the entire ClientHello and ServerHello.

2. A message consists of a JSON metadata header, a synthetic byte body,
   and a four-byte frame length. The base hello sizes represent OTHER
   handshake content and are configurable. This is not wire-compatible
   with TLS, QUIC, WireGuard, or IKEv2.

3. Flight 1 is ClientHello. Flight 2 contains ServerHello plus a server
   Finished. Flight 3 is client Finished. Each flight's bytes are split
   into payloads at MTU minus illustrative IP, UDP and fragment headers.
   A flight of N packets succeeds only when all N packets arrive in a
   single attempt. Failed attempts retry the WHOLE flight after a timeout.
   Real TCP, QUIC and IKEv2 recovery rules vary considerably.

4. For a packet of B wire bytes, serialization delay is 8B/kbps ms.
   Packet arrival = send time + RTT/2 + serialization + uniform jitter.
   Each packet independently has the configured loss probability.
   Trials use independent, reproducible seeded random streams and asyncio
   coroutines, but advance only a VIRTUAL clock. They do not benchmark
   actual network latency, cryptographic CPU, batteries or radios.

5. The mean/p50/p95/p99 latency fields include ONLY successful handshakes.
   Wire-byte means include retransmissions AND failed trials. Extra
   MiB/day = extra mean wire bytes * configured handshakes/day / 2^20.
   This is traffic accounting, NOT a carrier bill. Compare success rates
   when comparing conditional latency across suites.

6. In the downgrade experiment the original client offer includes both
   hybrid and classical. The attacker changes only the in-transit hello,
   so the client remembers a different transcript from the server. In
   insecure mode, the model skips Finished authentication and may accept
   the classical fallback. With authenticated transcript, the client
   rejects a changed hello. A local require-PQ policy independently
   prevents fallback. A hash ALONE is not authentication; this educational
   model uses HMAC with a synthetic shared value to demonstrate the idea.

7. Use --mtu 256 or --loss .1 to stress fragmentation and loss. Use
   --timeout-ms and --max-retries to explore retry policies. A size
   increase alone can cause more packets and serialization but DOES NOT
   automatically add a round trip. Retransmission can add timeout delay.

8. Presets are illustrative scenarios: mobile, satellite, iot. They are
   not measurements of carrier networks, orbital links, IoT standards,
   real TLS 1.3 deployments, or a specific VPN. Validate against field
   measurements before making engineering decisions.

Examples:
  python hybrid_pq_analyzer.py run --profile iot --suite mlkem1024 --trials 200
  python hybrid_pq_analyzer.py compare --profile mobile --mtu 300 --loss .07
  python hybrid_pq_analyzer.py matrix --trials 500 --csv matrix.csv
  python hybrid_pq_analyzer.py attack --profile satellite --trace

Sources for input sizes and protocol concepts:
  https://doi.org/10.6028/NIST.FIPS.203
  https://www.rfc-editor.org/rfc/rfc10024
  https://www.rfc-editor.org/rfc/rfc9954
  https://www.rfc-editor.org/rfc/rfc8446
"""


def add_shared_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--profile", choices=tuple(PROFILES), default="mobile")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--trials", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--daily-handshakes", type=int, default=1000)
    parser.add_argument("--client-base", type=int, default=220)
    parser.add_argument("--server-base", type=int, default=500)
    parser.add_argument("--finish-size", type=int, default=48)
    parser.add_argument("--mtu", type=int)
    parser.add_argument("--rtt-ms", type=float)
    parser.add_argument("--jitter-ms", type=float)
    parser.add_argument("--loss", type=float)
    parser.add_argument("--bandwidth-kbps", type=float)
    parser.add_argument("--timeout-ms", type=float)
    parser.add_argument("--max-retries", type=int)
    parser.add_argument("--burst-gap-ms", type=float)
    parser.add_argument("--json", metavar="FILE", help="save structured results")
    parser.add_argument("--csv", metavar="FILE", help="save summary table")
    parser.add_argument("--report", metavar="FILE", help="save Markdown study report")


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Async virtual-time hybrid/PQ handshake size and loss analyzer",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command")

    demo = sub.add_parser("demo", help="3 profiles and 3 exchange types")
    add_shared_options(demo)
    demo.add_argument("--suites", default="x25519,mlkem768,x25519_mlkem768")

    run = sub.add_parser("run", help="simulate one suite and profile")
    add_shared_options(run)
    run.add_argument("--suite", choices=tuple(SUITES), default="x25519_mlkem768")
    run.add_argument("--offers", help="comma-separated client suite preferences")
    run.add_argument("--server-suites", help="comma-separated server-supported suites")
    run.add_argument("--attacker", action="store_true", help="strip all PQ offers")
    run.add_argument("--insecure", action="store_true",
                     help="disable transcript checks for teaching only")
    run.add_argument("--require-pq", action="store_true")
    run.add_argument("--trace", action="store_true", help="print trial zero packet trace")

    compare = sub.add_parser("compare", help="compare suites on one profile")
    add_shared_options(compare)
    compare.add_argument("--suites", default="x25519,mlkem768,x25519_mlkem768")

    matrix = sub.add_parser("matrix", help="compare suites on all 3 profiles")
    add_shared_options(matrix)
    matrix.add_argument("--suites", default="x25519,mlkem768,x25519_mlkem768")

    attack = sub.add_parser("attack", help="four downgrade outcomes")
    add_shared_options(attack)
    attack.add_argument("--trace", action="store_true")

    theory = sub.add_parser("theory", help="closed-form loss estimate vs trials")
    add_shared_options(theory)
    theory.add_argument("--suite", choices=tuple(SUITES),
                        default="x25519_mlkem768")

    sweep = sub.add_parser("sweep", help="study MTU and loss sensitivity")
    add_shared_options(sweep)
    sweep.add_argument("--suite", choices=tuple(SUITES),
                       default="x25519_mlkem768")
    sweep.add_argument("--mtus", default="256,512,1280,1500")
    sweep.add_argument("--losses", default="0,.01,.05,.1")

    sub.add_parser("explain", help="explain model equations and limitations")
    sub.add_parser("catalog", help="list exchange sizes and network presets")
    sub.add_parser("selftest", help="run built-in meaningful invariant checks")
    return parser


async def selftest() -> None:
    """Minimal invariants and end-to-end checks using only the standard library."""
    for suite in SUITES.values():
        suite.validate()
    for profile in PROFILES.values():
        profile.validate()
    assert SUITES["x25519_mlkem768"].client_share == 1216
    assert SUITES["x25519_mlkem768"].server_share == 1120

    message = Message("example", {"a": [1, 2]}, b"\x00\xff" * 100)
    assert Message.decode_many(message.encode()) == [message]
    try:
        Message.decode_many(message.encode()[:-1])
    except ModelError:
        pass
    else:
        raise AssertionError("truncated frame was accepted")
    for size in (0, 1, 39, 40, 41, 1000):
        data = b"Z" * size
        chunks = fragment_bytes(data, "test", 40)
        assert reassemble(chunks, len(chunks)) == data
        assert all(len(chunk.payload) <= 40 for chunk in chunks)

    reliable = replace(PROFILES["mobile"], loss=0, jitter_ms=0)
    for suite in ("x25519", "mlkem512", "mlkem768", "mlkem1024",
                  "x25519_mlkem512", "x25519_mlkem768", "x25519_mlkem1024"):
        result = await handshake(Scenario(suite=suite, profile=reliable))
        assert result.success, (suite, result.reason)
        assert result.suite_selected == suite
        assert result.counters.lost_packets == 0
        assert result.counters.sent_packets >= 3
        assert result.counters.transmitted_bytes >= (
            result.wire_hello_bytes + result.wire_server_flight_bytes +
            result.wire_client_finished_bytes)

    secure = Scenario(profile=reliable, offered=("x25519_mlkem768", "x25519"),
                      attacker=True, transcript_auth=True)
    detected = await handshake(secure)
    assert not detected.success and detected.reason == (
        "transcript_mismatch_downgrade_detected")
    vulnerable = await handshake(replace(secure, transcript_auth=False))
    assert vulnerable.success and vulnerable.downgrade_succeeded
    blocked = await handshake(replace(secure, require_pq=True,
                                      transcript_auth=False))
    assert not blocked.success and blocked.reason == "pq_required_by_policy"
    no_fallback = await handshake(replace(secure, offered=("x25519_mlkem768",)))
    assert not no_fallback.success and no_fallback.reason == "no_shared_suite"

    small = replace(PROFILES["iot"], loss=0, jitter_ms=0)
    classical = await handshake(Scenario(suite="x25519", profile=small))
    hybrid = await handshake(Scenario(profile=small))
    assert hybrid.counters.sent_packets > classical.counters.sent_packets
    assert hybrid.counters.transmitted_bytes > classical.counters.transmitted_bytes
    assert hybrid.counters.retry_flights == 0

    total_loss = replace(PROFILES["iot"], loss=1, max_retries=2)
    failed = await handshake(Scenario(profile=total_loss))
    assert not failed.success and failed.counters.retry_flights == 2
    assert failed.counters.lost_packets == failed.counters.sent_packets

    sample = Scenario(profile=reliable)
    summary_a, trials_a = await run_trials(sample, 8, 3)
    summary_b, trials_b = await run_trials(sample, 8, 5)
    assert summary_a.as_dict() == summary_b.as_dict()
    assert [r.as_dict() for r in trials_a] == [r.as_dict() for r in trials_b]
    assert summary_a.success_rate == 1
    estimate = estimate_scenario(sample)
    assert estimate["estimated_success_rate"] == 1
    assert math.isclose(estimate["estimated_mean_wire_bytes"],
                        summary_a.mean_wire_bytes, abs_tol=.001)
    uncertain = Scenario(profile=replace(PROFILES["iot"], loss=.2))
    predicted = estimate_scenario(uncertain)
    assert 0 < predicted["estimated_success_rate"] < 1
    assert predicted["estimated_mean_packets"] > 0
    assert wilson_interval(0, 20)[0] == 0
    assert wilson_interval(20, 20)[1] == 1
    # A larger classical hello can itself cross an MTU; an extra RTT is
    # still not inserted unless an actual retransmission occurs.
    oversized = await handshake(Scenario(
        suite="x25519", profile=small, base_client_hello=2000))
    assert oversized.success and oversized.counters.retry_flights == 0
    assert oversized.counters.largest_flight_fragments > 1
    print("Self-test passed: frames, share sizes, all suites, packet counts, "
          "loss, retries, downgrade defense, theory, policy, reproducibility.")


async def async_main(args: argparse.Namespace) -> None:
    if args.command == "selftest":
        await selftest()
    elif args.command == "explain":
        print(EXPLANATION)
    elif args.command == "run":
        await command_run(args)
    elif args.command == "attack":
        await command_attack(args)
    elif args.command == "theory":
        await command_theory(args)
    elif args.command == "sweep":
        await command_sweep(args)
    elif args.command == "catalog":
        command_catalog()
    elif args.command in ("demo", "compare", "matrix"):
        await command_compare(args)
    else:
        raise ModelError("unknown command")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        arguments = ["demo", "--trials", "60"]
    args = make_parser().parse_args(arguments)
    try:
        asyncio.run(async_main(args))
    except (ModelError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
