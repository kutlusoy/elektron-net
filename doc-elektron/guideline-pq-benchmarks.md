# Guideline: PQ Transaction Benchmarks and Stress Tests

Status: phase 0 (size load, no signature verification)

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

### Not measurable this way

- The mempool. It always checks scripts with the standard flags, which reject witness
  version 2 before activation (`Witness version reserved for soft-fork upgrades`), so
  `-acceptnonstdtxn` does not help. Mempool and relay load can only be measured once PQ
  spends are standard, which needs the PQ branch.
- Signature verification time. SLH-DSA verification costs far more than size alone and
  is the likely node limit at 469 verifications per block.

## Open phases

1. Verifier CPU benchmark: SLH-DSA-SHA2-128s verify time per signature and per full block
   (469 signatures), SHRINCS comparison. Needs a verifier library.
2. Mempool and relay stress: flood with valid PQ spends once they are standard. Check
   `-maxmempool`, orphan limits, compact block reconstruction (8 KB witnesses), `getblocktemplate` size.
3. Snapshot and IBD: UTXO set growth with 40 byte programs, snapshot size, sync time
   from a PQ-heavy chain.
4. Miner and pool: template size and stratum job size with full PQ blocks, block
   propagation across real links.
