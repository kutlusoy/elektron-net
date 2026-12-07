# Guideline: PQ Transaction Benchmarks and Stress Tests

Status: size load, mempool and relay load, verification time measured

## Purpose

EIP-0002 (DOA-PQ) payments are about 20 times larger than a P2WPKH payment. Before a PQ
activation height is chosen, the limits of nodes, miners and pools under that size must be
known. This guideline describes the load test that exists now and what is still missing.

## Phase 0: size load test

`test/functional/feature_pq_sized_transactions.py`

An output with witness version 2 and a 40 byte program is not restricted by consensus
before activation. A spend with a 7,856 byte signature and a 32 byte public key (the
SLH-DSA-SHA2-128s sizes) therefore has the size of a real PQ payment. The test funds PQ
outputs, builds one-input, two-PQ-output payments and mines them in blocks.

```bash
PQ_TXS=10000 python3 test/functional/feature_pq_sized_transactions.py --configfile=<build>/test/config.ini
```

`PQ_TXS` sets the number of payments (default 100). Results are logged as `PQ-BENCH` lines.

### Measured (regtest, one container, no signature verification)

| Quantity | Value |
| --- | --- |
| Weight of one payment | 8,507 WU (8,048 bytes) |
| Payments per full block | 469 (3,990,911 WU) |
| Arithmetic throughput at 60 s blocks | 7.8 payments/s |
| Block build and connect, full block | 140 to 200 ms |
| Sustained block building | about 3,300 payments/s |
| One payment above the ceiling | block rejected |

The 469 payments per block match the estimate of the research paper. Pure size does not
make connecting a block slow: a full 3.8 MB block connects in under 200 ms including the
UTXO attestation. The bottleneck is block capacity, not node CPU for size alone.

### Several inputs per payment and payouts

Every input carries its own signature and witness (about 8,060 WU). `PQ_INPUTS` (default
`1,2,5,10,48,100`) runs `feature_pq_sized_transactions.py` for each shape.

| Inputs | Weight | Payments per block | Signatures per block | Block verification |
| --- | --- | --- | --- | --- |
| 1 | 8,507 WU | 469 | 469 | 0.41 s |
| 2 | 16,564 WU | 241 | 482 | 0.42 s |
| 5 | 40,735 WU | 98 | 490 | 0.43 s |
| 10 | 81,020 WU | 49 | 490 | 0.43 s |
| 48 | 387,186 WU | 10 | 480 | 0.42 s |
| 100 | 806,150 WU | 4 | 400 | 0.35 s |

The number of signatures per block stays at about 480, whatever the shape. Block
capacity is therefore a signature budget of about 8 per second. Many small payments and
few large ones use it equally.

Payout case: a miner holds 5 ELEK coinbase outputs and pays 500 ELEK at once. That is 100
inputs, 806,150 WU, 20 percent of a block and 88 ms of verification. Consensus accepts it. The
standard policy limit of 400,000 WU per transaction does not: the largest payment the
mempool takes has 48 inputs (396,834 WU, 240 ELEK from 5 ELEK coins), the 49th input is
rejected with `tx-size`. A 500 ELEK payout therefore needs three payments, or a
consolidation of the coins beforehand. Pools and miners should consolidate in quiet
periods and pay from larger outputs. `ppool` and `photonpool` now split such a payout by themselves and merge small wallet coins (see `benchmark-results-pq-pool-load.md`). Decision: the standard weight limit of 400,000 WU stays as it is. Transactions without post-quantum signatures continue to be sent next to the PQ ones, so a larger limit is not needed now; it can be revisited if PQ payments dominate.

### Mempool and relay: `mempool_pq_sized_load.py`

Witness version 2 spends are not standard before activation, so this test uses P2WSH
spends with a 7,893 byte witness (98 items of 80 bytes, one of 53, a 100 byte script) and
real witness version 2 outputs. The weight is 8,708 WU, 2 percent above a PQ payment.

| Quantity (1,200 payments) | Value |
| --- | --- |
| Mempool accept | 213 payments/s (test client and node share 4 cores) |
| Mempool size | 2.6 MB serialized, 15.9 MB memory (6 times) |
| Relay to a second node | 66 s for 1,200 payments (about 18 payments/s); 200 payments 15 s (13/s) |
| Node with `-maxmempool=5` | keeps 380 of 1,200, stays below the limit, evicts the cheapest |
| `getblocktemplate` with a full pool | 81 ms, 458 payments, 3,988,264 WU |
| Full block reaches a second node | about 1 ms (compact block, all payments already known) |

What does not fit into a block stays in the mempool and goes into the next block. At
more than 7.8 payments/s the queue grows and the fee decides the order.

Findings:

- Relay is the slowest part. The trickle (14 announcements/s per peer, plus 5 per 1,000
  queued) counts payments, not bytes. The same number of small transactions relayed
  at about 30 tx/s in the same setup, PQ payments at 13 to 18 tx/s, so size costs about
  a factor of two on top of the timers, but the sample is small and shares four cores
  with the test client. A burst of a full block (469 payments, 3.8 MB) needs about 25 to
  35 s to reach all peers.
  Peers that miss the burst fall back to downloading the block with missing payments,
  which then costs 3.8 MB.
- The mempool uses 6 times its serialized size in memory. The default `-maxmempool=300`
  holds about 19,000 payments, 40 blocks.
- Compact blocks work as intended while the mempools are in sync.

### Signature verification in the node: `src/bench/pq_verify.cpp`

The checks run in the node's own `CCheckQueue`, the queue that validation uses for script
checks, with the SPHINCS+ reference code (sha2-128s-simple, `src/bench/sphincsplus`, CC0;
it is a measuring tool, not consensus code). Build and run:

```bash
cmake -B build -DBUILD_BENCH=ON -DBUILD_PQ_BENCH=ON && cmake --build build -t bench_elektron
build/bin/bench_elektron -filter='PQVerify.*'
```

Measured on a 4 core container, one block of 469 signatures:

| Threads | Per signature | Full block | Signatures/s |
| --- | --- | --- | --- |
| 1 (main thread) | 0.478 ms | 0.224 s | 2,091 |
| 2 | 0.247 ms | 0.116 s | 4,056 |
| 4 (`-par` default) | 0.127 ms | 0.060 s | 7,854 |

The queue scales almost linearly (3.8 times on four cores). A full block verifies in 0.1 to
0.2 percent of the 60 s interval on four cores. The earlier figure of 0.88 ms from
`contrib/pq-bench/slhdsa_verify_bench.py` is the robust variant of the pyspx package and
too high. FIPS 205 corresponds to the simple variant measured here.

Consequences:

- Live operation: verification is not a bottleneck.
- Initial sync: 197,280 full blocks need about 12 hours on one thread and 3.3 hours on four.
  Real blocks will not all be full, so this is an upper bound. Snapshot bootstrap avoids it.
- A block full of 100-input payouts has 400 signatures and verifies in about 0.05 s on four cores.
- The measurement covers the signature check only. The hash of the message (sighash) and
  the script path of witness version 2 are not part of it.

### Mining templates, pools and miners at full load

Pool load with 100 simulated miners and the full results: [`benchmark-results-pq-pool-load.md`](./benchmark-results-pq-pool-load.md). Measured with `mempool_pq_sized_load.py` (1,200 payments in the mempool, 458 fit one block):

| Quantity | Value |
| --- | --- |
| `getblocktemplate`, one call | 70 to 81 ms, 7.66 MB of JSON |
| `getattestationbatch`, 1, 10 or 50 payout addresses | 62 to 65 ms, 7.65 MB of JSON, independent of the number of addresses |
| One `getblocktemplate` per payout address, 10 addresses | 623 ms, 76.6 MB of JSON |
| Stratum job to the miner | coinbase and a merkle branch of 9 hashes (288 bytes), independent of the load |

What a miner receives does not grow with the load. The load sits between the pool and its node.

- `elektron-net-ppool` paid all miners to one pool wallet and has no extranonce, so every
  miner gets the same template. It still asked the node once per connected miner and block
  (and every 30 s per miner). With 100 miners one block meant 100 identical calls: about
  8 s of node time, 770 MB of JSON and 100 parses of 7.7 MB in one Node.js event loop.
  Fixed: the miners now share one call per coinbase address (`TEMPLATE_SHARE_MS`, see
  `elektron-net-ppool` `doc-elektron/guideline-shared-block-template.md`). The batch call is
  not needed there; it is for pools with a different coinbase per miner.
- `elektron-net-photonpool` uses `getattestationbatch` and shares the payment set between
  candidates: one 7.7 MB call per tip, whatever the number of addresses. Its spot checks send a
  whole block to the node (`getblocktemplate` proposal); the limit `max_check_bytes` is 8 MiB
  and a full block is 7.6 MB as hex, so a full PQ block leaves almost no headroom.
- A pool with a slow link to its node or with little memory feels the template size first. Pool and node are usually on the same machine, where the cost is CPU
  and memory (serializing and parsing 7.7 MB per call), not bandwidth.

Public pools and solo miners without their own node: a miner at a public pool is not
affected by the template size. The pool's connection decides. A full block is 3.8 MB; over a
1 Mbit/s uplink it takes about 30 s without compact blocks, half of the 60 s interval. The
chance that a competing block appears meanwhile is roughly 1 - exp(-t/60), 39 percent at 30
s and 8 percent at 5 s (calculation, not a measurement). Compact blocks cut this to under a
second as long as the payments were relayed before, which the relay measurements above show to
be the weak point at a burst. Pools with poor links will lose more blocks than well connected
ones, which favours large pools. Measure it with real latency before a PQ activation height is
fixed (open phase 2).

## Signing time on hardware wallets (external figures, not verified here)

The tables below were published in a public post that quotes a benchmark by Blockstream
Research together with the Jade, Trezor, Ledger and BitBox teams. They were copied from a
screenshot of that post and have not been reproduced by us. Signing time of one signature:

| Signature | Jade Plus | Trezor Safe 3/5/7 | Ledger Nano gen5/s+ | BitBox02 Nova |
|---|---|---|---|---|
| SLH-DSA-SHA2-128 (7,856 B) | 52.85 s | 65.31 s | 120.12 s | 100.1 s |
| SPHINCS+ 2^40 (5,776 B) | 43.28 s | 53.45 s | 94.98 s | 78.4 s |
| SHRINCS-L (swn=96, 1,092 B) | 3.31 s | 3.01 s | 8.04 s | 5.5 s |
| UXMSS (SHRINCS-L, swn=140, 1,092 B) | 225.63 s | 264.74 s | 572.78 s | 334.6 s |
| UXMSS (SHRINCS-B, 324 B) | 21.75 s | 25.82 s | 41.83 s | 30.9 s |
| XMSS 2^10 (696 B) | 57.8 s | 75.63 s | 118.2 s | 79.6 s |

Elektron Net uses SLH-DSA-SHA2-128 (EIP-0002), the first row.

Consequences for Elektron Net:

- Nodes, miners and pools only verify. That cost is measured in this guideline (0.478 ms per
  signature on one thread) and is not affected by the signing time.
- A hardware wallet signs every input separately. A payment with 100 inputs (for example
  500 ELEK from 5 ELEK coinbase outputs) takes about 88 minutes of pure signing time on a
  Jade Plus and about 200 minutes on a Ledger, using the figures above. Pool payouts with many
  inputs are therefore not practical to sign on a hardware wallet. Software wallets are not
  affected.
- Few, large outputs keep both the signing time and the transaction weight low. This matches
  the splitting and consolidation of payouts described in guideline-payout-weight-limit.md.
- SHRINCS (and the variant SHRINCS+, which Adam Back is reported to favour for Bitcoin) signs
  in 3 to 8 seconds on the same devices with a 1,092 byte signature. It is a different scheme
  and would be a consensus decision in a new EIP. EIP-0002 specifies SLH-DSA and nothing is
  changed here. Before such a decision its security assumptions, the state that a signer has
  to keep, and the maturity of its implementations must be checked.

## Open phases

1. Final verifier: repeat the measurement inside `ConnectBlock` with the final FIPS 205
   code and the sighash of witness version 2, SHRINCS comparison once a verifier exists.
2. Relay under real network latency and the inventory trickle settings for 8 KB payments.
3. Snapshot and IBD: UTXO set growth with 40 byte programs, snapshot size, sync time
   from a PQ-heavy chain.
4. Miner and pool: template size and stratum job size with full PQ blocks, block
   propagation across real links.
