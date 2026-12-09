# Hybrid PQ handshake study

## Scope

Synthetic protocol model with virtual-time asyncio packet delivery. This is an educational estimate, not a TLS/VPN implementation or measured carrier data.

Trials per scenario: 1000. Daily handshake volume: 1,000.

## Measured scenario summary

| Profile | Exchange | Success | Mean latency (ms) | P95 latency (ms) | Mean wire B | Mean packets | MiB/day |
|---|---|---:|---:|---:|---:|---:|---:|
| mobile | x25519 | 100.0% | 127.56 | 315.94 | 1,562.6 | 3.1 | 1.49 |
| mobile | mlkem768 | 100.0% | 146.34 | 335.76 | 3,971.7 | 5.2 | 3.79 |
| mobile | x25519_mlkem768 | 100.0% | 149.23 | 338.95 | 4,086.8 | 5.2 | 3.90 |
| satellite | x25519 | 100.0% | 995.51 | 1,038.36 | 1,547.4 | 3.0 | 1.48 |
| satellite | mlkem768 | 100.0% | 1,095.97 | 2,413.36 | 3,947.5 | 5.2 | 3.77 |
| satellite | x25519_mlkem768 | 100.0% | 1,073.19 | 2,396.63 | 4,012.2 | 5.1 | 3.83 |
| iot | x25519 | 100.0% | 551.97 | 1,387.47 | 1,970.0 | 8.2 | 1.88 |
| iot | mlkem768 | 99.2% | 962.21 | 1,979.58 | 6,566.4 | 27.1 | 6.26 |
| iot | x25519_mlkem768 | 99.5% | 946.85 | 1,975.58 | 6,613.7 | 26.8 | 6.31 |

Latency is conditional on success. Mean wire bytes include retransmissions and failed attempts.

## Additional bandwidth versus classical exchange

| Profile | Exchange | Additional B/handshake | Additional MiB/day |
|---|---|---:|---:|
| mobile | x25519 | +0.0 | +0.00 |
| mobile | mlkem768 | +2,409.1 | +2.30 |
| mobile | x25519_mlkem768 | +2,524.2 | +2.41 |
| satellite | x25519 | +0.0 | +0.00 |
| satellite | mlkem768 | +2,400.1 | +2.29 |
| satellite | x25519_mlkem768 | +2,464.8 | +2.35 |
| iot | x25519 | +0.0 | +0.00 |
| iot | mlkem768 | +4,596.4 | +4.38 |
| iot | x25519_mlkem768 | +4,643.7 | +4.43 |

## Flight and loss analysis

### mobile / x25519

Observed success: 100.00%; approximate 95% Wilson interval: [99.62%, 100.00%]. Independent-loss prediction: 100.00%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 415 | 1 | 98.00% |
| server_flight | 811 | 1 | 98.00% |
| client_finished | 181 | 1 | 98.00% |

### mobile / mlkem768

Observed success: 100.00%; approximate 95% Wilson interval: [99.62%, 100.00%]. Independent-loss prediction: 100.00%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 1574 | 2 | 96.04% |
| server_flight | 1870 | 2 | 96.04% |
| client_finished | 181 | 1 | 98.00% |

### mobile / x25519_mlkem768

Observed success: 100.00%; approximate 95% Wilson interval: [99.62%, 100.00%]. Independent-loss prediction: 100.00%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 1620 | 2 | 96.04% |
| server_flight | 1909 | 2 | 96.04% |
| client_finished | 181 | 1 | 98.00% |

### satellite / x25519

Observed success: 100.00%; approximate 95% Wilson interval: [99.62%, 100.00%]. Independent-loss prediction: 100.00%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 415 | 1 | 98.50% |
| server_flight | 811 | 1 | 98.50% |
| client_finished | 181 | 1 | 98.50% |

### satellite / mlkem768

Observed success: 100.00%; approximate 95% Wilson interval: [99.62%, 100.00%]. Independent-loss prediction: 100.00%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 1574 | 2 | 97.02% |
| server_flight | 1870 | 2 | 97.02% |
| client_finished | 181 | 1 | 98.50% |

### satellite / x25519_mlkem768

Observed success: 100.00%; approximate 95% Wilson interval: [99.62%, 100.00%]. Independent-loss prediction: 100.00%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 1620 | 2 | 97.02% |
| server_flight | 1909 | 2 | 97.02% |
| client_finished | 181 | 1 | 98.50% |

### iot / x25519

Observed success: 100.00%; approximate 95% Wilson interval: [99.62%, 100.00%]. Independent-loss prediction: 99.98%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 415 | 2 | 90.25% |
| server_flight | 811 | 4 | 81.45% |
| client_finished | 181 | 1 | 95.00% |

### iot / mlkem768

Observed success: 99.20%; approximate 95% Wilson interval: [98.43%, 99.59%]. Independent-loss prediction: 98.88%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 1574 | 8 | 66.34% |
| server_flight | 1870 | 9 | 63.02% |
| client_finished | 181 | 1 | 95.00% |

### iot / x25519_mlkem768

Observed success: 99.50%; approximate 95% Wilson interval: [98.83%, 99.79%]. Independent-loss prediction: 98.88%.

| Flight | Payload frame B | Fragments | One-attempt success |
|---|---:|---:|---:|
| client_hello | 1620 | 8 | 66.34% |
| server_flight | 1909 | 9 | 63.02% |
| client_finished | 181 | 1 | 95.00% |

## Inputs and assumptions

| Profile | MTU B | RTT ms | Packet loss | Link kbps | Retry timeout ms | Max retries |
|---|---:|---:|---:|---:|---:|---:|
| mobile | 1280 | 75 | 2.00% | 12000 | 210 | 3 |
| satellite | 1280 | 620 | 1.50% | 2000 | 1450 | 3 |
| iot | 256 | 180 | 5.00% | 120 | 520 | 4 |

Whole-flight retry is an intentionally simple reliability policy. Packets are lost independently. An MTU boundary increases packet count, but retransmission adds the retry delay. Synthetic CPU costs, hello sizes, transport headers and preset link values are illustrative. Keys are never created or exchanged.

## Source standards

- [NIST FIPS 203](https://doi.org/10.6028/NIST.FIPS.203): ML-KEM public key and ciphertext sizes.
- [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024): X25519MLKEM768 combined share lengths.
- [RFC 9954](https://www.rfc-editor.org/rfc/rfc9954): hybrid exchange construction.
- [RFC 8446](https://www.rfc-editor.org/rfc/rfc8446): TLS 1.3 transcript and Finished authentication.
