# Benchmark Results: Pool Load with Mixed Normal and PQ-sized Transactions

Status: one section per pool. `ppool` (PPLNS) is measured; `photonpool` (solo, PPLNS, PPS) and `pool` (solo) follow in their own sections of this file.

| Pool | Modes | Repository | Measured commit | Status |
| --- | --- | --- | --- | --- |
| `ppool` | PPLNS | [kutlusoy/elektron-net-ppool](https://github.com/kutlusoy/elektron-net-ppool) | `10ac98f` (runs A, B), `e871c34` (run C) | measured |
| `photonpool` | solo, PPLNS, PPS | [kutlusoy/elektron-net-photonpool](https://github.com/kutlusoy/elektron-net-photonpool) | | in progress |
| `pool` | solo | [kutlusoy/elektron-net-pool](https://github.com/kutlusoy/elektron-net-pool) | | not yet |

Node and tests: [kutlusoy/elektron-net](https://github.com/kutlusoy/elektron-net), branch `DOAPQ`, test `test/functional/pool_pq_mixed_load.py`. The simulated miners: `test/load/stratum-sim.js` in `elektron-net-ppool`.

## Setup

- Date: December 6, 2026. One container, 4 cores, 16 GB RAM, regtest. Node, pool, simulated miners and the test client share the same cores, as pool and node usually do on one machine.
- Node: `elektron-net`, branch `DOAPQ`.
- Mempool: 3,000 normal transactions and 3,000 PQ-sized payments (one input with a 7,893 byte witness, two witness version 2 outputs, 8,708 WU), see `mempool_pq_sized_load.py` for why a standard P2WSH spend stands in for the not yet standard PQ spend.
- 100 simulated Stratum miners (`elektron-net-ppool/test/load/stratum-sim.js`), user agent NerdMinerV2.
- Test: `test/functional/pool_pq_mixed_load.py`, started as

```bash
PPOOL_DIR=/path/to/elektron-net-ppool PQ_TXS=3000 MINERS=100 PQ_RESULTS_FILE=results.txt \
  python3 test/functional/pool_pq_mixed_load.py --configfile=build/test/config.ini
```

## Pool `ppool` (PPLNS)

Repository: [kutlusoy/elektron-net-ppool](https://github.com/kutlusoy/elektron-net-ppool), branch `DOAPQ`, with the shared block template (`TEMPLATE_SHARE_MS` 0 and 1000). Mode: PPLNS (the only one of this pool).

### Run A: raw results

```
pool address: rbe1q6du4jmle0x0yhxthklzm848dtxquahk959e7jn
PQ-sized payment: 8708 WU
mixed mempool: 6000 transactions (3000 normal, 3000 PQ-sized), 6.84 MB, accepted 57 tx/s
relay of the mixed mempool: 287.5 s
getblocktemplate with the mixed mempool: 132 ms, 6.74 MB of JSON, 3315 transactions, 3988020 WU
[TEMPLATE_SHARE_MS=0] 100 miners connected and got a job: 14.0 s, 100 getblocktemplate calls
[TEMPLATE_SHARE_MS=0] new block 1: 161 getblocktemplate calls, all 100 miners hold the new job after 19204 ms (median 10792 ms)
[TEMPLATE_SHARE_MS=0] new block 2: 238 getblocktemplate calls, all 100 miners hold the new job after 51205 ms (median 25552 ms)
[TEMPLATE_SHARE_MS=0] new block 3: 200 getblocktemplate calls, all 100 miners hold the new job after 31296 ms (median 22460 ms)
[TEMPLATE_SHARE_MS=0] CPU for the 3 blocks: pool 181.5 s, node 25.0 s
[TEMPLATE_SHARE_MS=0] pool peak memory: 3688 MB
[TEMPLATE_SHARE_MS=1000] 100 miners connected and got a job: 1.0 s, 1 getblocktemplate calls
[TEMPLATE_SHARE_MS=1000] new block 1: 1 getblocktemplate calls, all 100 miners hold the new job after 300 ms (median 271 ms)
[TEMPLATE_SHARE_MS=1000] new block 2: 1 getblocktemplate calls, all 100 miners hold the new job after 333 ms (median 294 ms)
[TEMPLATE_SHARE_MS=1000] new block 3: 1 getblocktemplate calls, all 100 miners hold the new job after 378 ms (median 335 ms)
[TEMPLATE_SHARE_MS=1000] CPU for the 3 blocks: pool 0.8 s, node 0.5 s
[TEMPLATE_SHARE_MS=1000] pool peak memory: 260 MB
100 blocks found through the pool: answer to the miner: median 1 ms; block accepted by the node: median 51 ms, max 155 ms
transactions in those blocks: first 3315 (3989100 WU), total 6000, mempool left 0
payout: 100 miners, 24907999168 lep, one transaction 53cfe7a713438e47
payout transaction: 39393 WU, 99 inputs, 101 outputs
ledger, transaction and miner wallet agree: 100 miners, 24907999168 lep, all CONFIRMED
pool peak memory over the whole run: 387 MB
```

### Reading of run A

Template sharing, 100 miners, mempool of 6,000 mixed transactions (a full template is 6.7 MB of JSON):

| | one call per miner (`TEMPLATE_SHARE_MS=0`) | shared (`TEMPLATE_SHARE_MS=1000`) |
| --- | --- | --- |
| `getblocktemplate` calls per new block | 161, 238, 200 | 1 |
| time until all 100 miners hold the new job | 19 s, 51 s, 31 s (median 11 to 26 s) | 0.30 s, 0.33 s, 0.38 s |
| pool CPU for 3 blocks | 181.5 s | 0.8 s |
| node CPU for 3 blocks | 25.0 s | 0.5 s |
| pool peak memory | 3,688 MB | 260 MB |

- The time until all miners hold the new job is the window in which a miner still works on the old block and finds only stale shares. Against a 60 s block interval, 19 to 51 s is a large part of the interval; 0.3 s is half a percent. Without sharing, a pool with 100 connected miners and full PQ blocks does not keep up.
- More calls than miners (161 to 238 for 100 miners): the periodic refresh of the miners (every 30 s) adds to the burst at each block.
- The sharing makes the cost independent of the number of miners; it depends on the template size only (70 to 130 ms of node time per call).

Found blocks, 100 miners each find one block through the pool:

- The pool answers the miner after 1 ms (before the accounting and the block submission are finished). The node has the block after a median of 51 ms, at most 155 ms.
- The first block holds 3,315 transactions (3,989,100 WU), the second the remaining 2,685. All 6,000 transactions are mined.
- Payout: one transaction for 100 miners, 99 inputs (coinbase outputs of the pool wallet), 101 outputs, 39,393 WU. The ledger, the transaction outputs and the miner wallets agree to the lepton (24,907,999,168 lep), every ledger row is `CONFIRMED`.

Consequence for PQ: the payout transaction spends 99 coinbase outputs. With PQ signatures every input carries about 8 KB of witness. 99 PQ inputs are about 800,000 WU, twice the standard limit of 400,000 WU per transaction (see `guideline-pq-benchmarks.md`, payout case). `ppool` sends one `sendmany` for all miners; with PQ inputs this transaction is not standard and is not relayed. The pool wallet needs to consolidate its coinbase outputs or `ppool` has to split a payout into several transactions.

### Run B: stale and duplicate work, same setup

Run B repeats run A (the results agree) and adds a probe: every miner sends one share per second with a random nonce for its current job. At a high session difficulty a share for a current job is answered "Difficulty too low"; "Job not found" means the pool has already dropped the job, so the share is stale. Each stale share is about one second of stale work of one miner.

```
pool address: rbe1qkx9spf7wc9sedev56mwptfex9vsnz0ka74tdm6
PQ-sized payment: 8708 WU
mixed mempool: 6000 transactions (3000 normal, 3000 PQ-sized), 6.84 MB, accepted 56 tx/s
relay of the mixed mempool: 305.5 s
getblocktemplate with the mixed mempool: 122 ms, 6.74 MB of JSON, 3315 transactions, 3988020 WU
[TEMPLATE_SHARE_MS=0] 100 miners connected and got a job: 14.0 s, 100 getblocktemplate calls
[TEMPLATE_SHARE_MS=0] new block 1: 187 getblocktemplate calls, all 100 miners hold the new job after 19954 ms (median 8227 ms)
[TEMPLATE_SHARE_MS=0] new block 2: 213 getblocktemplate calls, all 100 miners hold the new job after 51472 ms (median 23311 ms)
[TEMPLATE_SHARE_MS=0] new block 3: 200 getblocktemplate calls, all 100 miners hold the new job after 30008 ms (median 17569 ms)
[TEMPLATE_SHARE_MS=0] probe shares during the 3 blocks: 10032 shares, 4804 stale (47.9 %), 0 duplicate, answers {"Difficulty too low": 5228, "Job not found": 2024, "Job Template not found": 2780}
[TEMPLATE_SHARE_MS=0] jobs that repeat earlier work of the same miner: 0 of 5070
[TEMPLATE_SHARE_MS=0] CPU for the 3 blocks: pool 182.2 s, node 24.3 s
[TEMPLATE_SHARE_MS=0] pool peak memory: 3360 MB
[TEMPLATE_SHARE_MS=1000] 100 miners connected and got a job: 1.0 s, 1 getblocktemplate calls
[TEMPLATE_SHARE_MS=1000] new block 1: 1 getblocktemplate calls, all 100 miners hold the new job after 642 ms (median 587 ms)
[TEMPLATE_SHARE_MS=1000] new block 2: 1 getblocktemplate calls, all 100 miners hold the new job after 763 ms (median 711 ms)
[TEMPLATE_SHARE_MS=1000] new block 3: 1 getblocktemplate calls, all 100 miners hold the new job after 397 ms (median 341 ms)
[TEMPLATE_SHARE_MS=1000] probe shares during the 3 blocks: 216 shares, 52 stale (24.1 %), 0 duplicate, answers {"Difficulty too low": 164, "Job not found": 52}
[TEMPLATE_SHARE_MS=1000] jobs that repeat earlier work of the same miner: 0 of 424
[TEMPLATE_SHARE_MS=1000] CPU for the 3 blocks: pool 1.1 s, node 0.4 s
[TEMPLATE_SHARE_MS=1000] pool peak memory: 281 MB
100 blocks found through the pool: answer to the miner: median 1 ms; block accepted by the node: median 51 ms, max 181 ms
transactions in those blocks: first 3315 (3989100 WU), total 6000, mempool left 0
payout: 100 miners, 24907999477 lep, one transaction bf57f4c3897e568a
payout transaction: 39395 WU, 99 inputs, 101 outputs
ledger, transaction and miner wallet agree: 100 miners, 24907999477 lep, all CONFIRMED
pool peak memory over the whole run: 351 MB
```

| | one call per miner | shared |
| --- | --- | --- |
| probe shares during 3 blocks | 10,032 | 216 |
| stale | 4,804 | 52 |
| stale work per miner and block | 16.0 s (27 % of the 60 s interval) | 0.17 s (0.3 %) |
| duplicate shares | 0 | 0 |
| jobs that repeat earlier work of the same miner | 0 of 5,070 | 0 of 424 |

- The shares in the shared run are fewer because the window is short (the miners get the job within 0.3 to 0.8 s); the figure to compare is the stale work per miner and block.
- No duplicates: the pool rotates version bits and the time of every job, no miner got the same header data twice. The probe cannot show duplicates caused by a miner that exhausts its nonce range; that needs hashing miners.
- Without sharing, a miner works on a dead block for a quarter of the block interval. Every stale share is lost work and, at a fixed share target, lost pay.

### Run C: block detection by polling, shared template, 600 transactions, 8 blocks

Without ZMQ `ppool` notices a block by polling `getmininginfo` (every 500 ms). The interval is now `BLOCK_POLL_INTERVAL_MS`. (The node build used here has no ZMQ; a pool at a node with `zmqpubrawblock` and `ELEKTRON_ZMQ_HOST` needs no polling.)

Polling 500 ms:

```
pool address: rbe1qxu8wte6sdx64zzj0d7qrl0g4php7m0ewx32vvk
PQ-sized payment: 8708 WU
mixed mempool: 600 transactions (300 normal, 300 PQ-sized), 0.68 MB, accepted 486 tx/s
relay of the mixed mempool: 31.6 s
getblocktemplate with the mixed mempool: 61 ms, 5.16 MB of JSON, 600 transactions, 2736900 WU
[TEMPLATE_SHARE_MS=1000] 100 miners connected and got a job: 1.0 s, 1 getblocktemplate calls
[TEMPLATE_SHARE_MS=1000] new block 1: 1 getblocktemplate calls, all 100 miners hold the new job after 329 ms (median 301 ms)
[TEMPLATE_SHARE_MS=1000] new block 2: 1 getblocktemplate calls, all 100 miners hold the new job after 432 ms (median 395 ms)
[TEMPLATE_SHARE_MS=1000] new block 3: 1 getblocktemplate calls, all 100 miners hold the new job after 315 ms (median 285 ms)
[TEMPLATE_SHARE_MS=1000] new block 4: 1 getblocktemplate calls, all 100 miners hold the new job after 409 ms (median 373 ms)
[TEMPLATE_SHARE_MS=1000] new block 5: 1 getblocktemplate calls, all 100 miners hold the new job after 287 ms (median 259 ms)
[TEMPLATE_SHARE_MS=1000] new block 6: 1 getblocktemplate calls, all 100 miners hold the new job after 348 ms (median 328 ms)
[TEMPLATE_SHARE_MS=1000] new block 7: 1 getblocktemplate calls, all 100 miners hold the new job after 474 ms (median 438 ms)
[TEMPLATE_SHARE_MS=1000] new block 8: 1 getblocktemplate calls, all 100 miners hold the new job after 316 ms (median 296 ms)
[TEMPLATE_SHARE_MS=1000] probe shares during the 8 blocks: 374 shares, 65 stale, 0 duplicate, answers {"Difficulty too low": 309, "Job not found": 65}
[TEMPLATE_SHARE_MS=1000] stale work per miner and block: 0.08 s (of a 60 s block interval: 0.14 %)
[TEMPLATE_SHARE_MS=1000] jobs that repeat earlier work of the same miner: 0 of 863
[TEMPLATE_SHARE_MS=1000] CPU for the 8 blocks: pool 1.5 s, node 0.4 s
[TEMPLATE_SHARE_MS=1000] pool peak memory: 293 MB
```

Polling 100 ms:

```
pool address: rbe1q4rshyjxa50jvjecq632fwayt2zedwkv49a7pcp
PQ-sized payment: 8708 WU
mixed mempool: 600 transactions (300 normal, 300 PQ-sized), 0.68 MB, accepted 471 tx/s
relay of the mixed mempool: 48.0 s
getblocktemplate with the mixed mempool: 60 ms, 5.16 MB of JSON, 600 transactions, 2736900 WU
[TEMPLATE_SHARE_MS=1000] 100 miners connected and got a job: 1.0 s, 1 getblocktemplate calls
[TEMPLATE_SHARE_MS=1000] new block 1: 1 getblocktemplate calls, all 100 miners hold the new job after 179 ms (median 165 ms)
[TEMPLATE_SHARE_MS=1000] new block 2: 1 getblocktemplate calls, all 100 miners hold the new job after 193 ms (median 174 ms)
[TEMPLATE_SHARE_MS=1000] new block 3: 1 getblocktemplate calls, all 100 miners hold the new job after 212 ms (median 192 ms)
[TEMPLATE_SHARE_MS=1000] new block 4: 1 getblocktemplate calls, all 100 miners hold the new job after 138 ms (median 121 ms)
[TEMPLATE_SHARE_MS=1000] new block 5: 1 getblocktemplate calls, all 100 miners hold the new job after 147 ms (median 130 ms)
[TEMPLATE_SHARE_MS=1000] new block 6: 1 getblocktemplate calls, all 100 miners hold the new job after 157 ms (median 138 ms)
[TEMPLATE_SHARE_MS=1000] new block 7: 1 getblocktemplate calls, all 100 miners hold the new job after 179 ms (median 161 ms)
[TEMPLATE_SHARE_MS=1000] new block 8: 1 getblocktemplate calls, all 100 miners hold the new job after 195 ms (median 174 ms)
[TEMPLATE_SHARE_MS=1000] probe shares during the 8 blocks: 174 shares, 36 stale, 0 duplicate, answers {"Difficulty too low": 138, "Job not found": 36}
[TEMPLATE_SHARE_MS=1000] stale work per miner and block: 0.04 s (of a 60 s block interval: 0.07 %)
[TEMPLATE_SHARE_MS=1000] jobs that repeat earlier work of the same miner: 0 of 809
[TEMPLATE_SHARE_MS=1000] CPU for the 8 blocks: pool 1.1 s, node 0.4 s
[TEMPLATE_SHARE_MS=1000] pool peak memory: 294 MB
```

| | polling 500 ms | polling 100 ms |
| --- | --- | --- |
| all 100 miners hold the new job after | 287 to 474 ms | 138 to 212 ms |
| stale work per miner and block | 0.08 s (0.14 %) | 0.04 s (0.07 %) |

About half of the remaining delay at 500 ms is the polling. At 100 ms the rest is building and sending the job to 100 miners (template call 70 to 130 ms, job per miner). The stale counts of one run are small samples (65 and 36 shares); read them as an order of magnitude.

## Pool `photonpool` (solo, PPLNS, PPS)

Repository: [kutlusoy/elektron-net-photonpool](https://github.com/kutlusoy/elektron-net-photonpool). In progress: the three modes are measured on their own ports (`[[stratum.ports]]`), see below when finished.

## Pool `pool` (solo)

Repository: [kutlusoy/elektron-net-pool](https://github.com/kutlusoy/elektron-net-pool). Not yet measured.

## Limits of these results

- Regtest, one machine. No network latency and no real ASIC hardware. The simulated miners send no work; shares carry random nonces. Block propagation between several nodes is not part of this test.
- The PQ-sized payments carry a standard P2WSH witness of the size of a PQ spend, not a PQ signature. The cost of verifying real signatures is in `guideline-pq-benchmarks.md`.
- Each pool section lists the pools covered so far; the others are marked as not yet measured.
