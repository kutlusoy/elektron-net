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
periods and pay from larger outputs. A larger standard weight limit for PQ inputs is an
open protocol question for EIP-0002.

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

### Signature verification: `contrib/pq-bench/slhdsa_verify_bench.py`

Measured with the SPHINCS+ reference code (sha2-128s-simple, same sizes as SLH-DSA-SHA2-128s,
4 core container, one thread, no assembly):

| Quantity | Value |
| --- | --- |
| Verify | 0.88 ms per signature (p99 1.0 ms) |
| Sign | about 870 ms |
| Full block, 469 signatures | 0.41 s on one thread (0.7 % of a 60 s interval) |

Verification is not the bottleneck while the chain is live. It matters for initial
sync: a chain of 197,280 full blocks would need about 22 hours on one thread, about
6 hours on four. Snapshot bootstrap (`getutxosnap`) avoids that. Parallel script check
threads (`-par`) apply to PQ inputs like to any other.

## Open phases

1. Verifier in the node: the same measurement inside `ConnectBlock` with the final
   FIPS 205 code, SHRINCS comparison once a verifier exists.
2. Relay under real network latency and the inventory trickle settings for 8 KB payments.
3. Snapshot and IBD: UTXO set growth with 40 byte programs, snapshot size, sync time
   from a PQ-heavy chain.
4. Miner and pool: template size and stratum job size with full PQ blocks, block
   propagation across real links.
