# Benchmark Results: Pool Load with Mixed Normal and PQ-sized Transactions

Status: one section per pool, and a complete re-run of all three pools with three transaction mixes and 100 to 1,000 miners (December 7, 2026). All three pools are measured: `ppool` (PPLNS), `photonpool` (solo, PPLNS, PPS) and `pool` (solo).

| Pool | Modes | Repository | Measured commit | Status |
| --- | --- | --- | --- | --- |
| `ppool` | PPLNS | [kutlusoy/elektron-net-ppool](https://github.com/kutlusoy/elektron-net-ppool) | `10ac98f` (runs A, B), `e871c34` (run C) | measured |
| `photonpool` | solo, PPLNS, PPS | [kutlusoy/elektron-net-photonpool](https://github.com/kutlusoy/elektron-net-photonpool) | `27b8aea` (and the commit before it) | measured |
| `pool` | solo | [kutlusoy/elektron-net-pool](https://github.com/kutlusoy/elektron-net-pool) | `acbf6ad` | measured |

Node and tests: [kutlusoy/elektron-net](https://github.com/kutlusoy/elektron-net), branch `DOAPQ`, test `test/functional/mining_pool_pq_mixed_load.py`. The simulated miners: `test/load/stratum-sim.js` in `elektron-net-ppool`.

## Setup

- Date: December 6, 2026. One container, 4 cores, 16 GB RAM, regtest. Node, pool, simulated miners and the test client share the same cores, as pool and node usually do on one machine.
- Node: `elektron-net`, branch `DOAPQ`.
- Mempool: 3,000 normal transactions and 3,000 PQ-sized payments (one input with a 7,893 byte witness, two witness version 2 outputs, 8,708 WU), see `mempool_pq_sized_load.py` for why a standard P2WSH spend stands in for the not yet standard PQ spend.
- 100 simulated Stratum miners (`elektron-net-ppool/test/load/stratum-sim.js`), user agent NerdMinerV2.
- Test: `test/functional/mining_pool_pq_mixed_load.py`, started as

```bash
PPOOL_DIR=/path/to/elektron-net-ppool PQ_TXS=3000 MINERS=100 PQ_RESULTS_FILE=results.txt \
  python3 test/functional/mining_pool_pq_mixed_load.py --configfile=build/test/config.ini
```

## Overview: 99 to 100 miners, full PQ blocks, current code of each pool

| Pool and mode | Calls to the node per block | Miners hold the new job after | Stale work per miner and block | Pool CPU, 6 blocks | Pool memory |
| --- | --- | --- | --- | --- | --- |
| `ppool` PPLNS | 1 | 0.3 to 0.5 s | 0.17 s (0.3 %) | 0.8 to 1.1 s | 260 to 280 MB |
| `photonpool` solo | 8 | 0.86 to 0.92 s | 0.56 s (0.9 %) | 0.9 s | 159 MB |
| `photonpool` PPLNS | 6 to 7 | 0.40 to 0.49 s | 0.00 s | 0.7 s | 171 MB |
| `photonpool` PPS | 5 to 7 | 0.42 to 0.57 s | 0.00 s | 0.8 s | 210 MB |
| `pool` solo | 1 | 0.30 to 0.72 s | 0.14 s (0.23 %) | 1.5 s | 365 MB |

Before the changes of this work: `ppool` 19 to 51 s and 27 % stale, `photonpool` solo 25 s and 22.6 % stale, `pool` 26 to 86 s and 34.7 % stale, each with several GB of memory and 130 to 470 s of pool CPU. The numbers come from the sections below; the probe of stale work differs a little per pool (see the sections), so read the table as an order of magnitude.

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

Repository: [kutlusoy/elektron-net-photonpool](https://github.com/kutlusoy/elektron-net-photonpool), branch `DOAPQ`. Measured before the solo change at the commit before `27b8aea`, after at `27b8aea` (solo candidates from one batch call). Release build (`cargo build --release`), `[[stratum.ports]]` for solo, PPLNS and PPS, 99 simulated miners on each port in turn, the same mempool of 6,000 mixed transactions as above. Test: `POOL=photonpool PHOTON_DIR=... PPOOL_DIR=... PQ_TXS=3000 MINERS=99 ROUNDS=6 python3 test/functional/mining_pool_pq_mixed_load.py`.

### Job distribution at a new block, 99 miners, full PQ blocks

| | solo before | solo after | PPLNS | PPS |
| --- | --- | --- | --- | --- |
| calls to the node per block | 322 to 329 | 8 | 6 to 7 | 5 to 7 |
| all miners hold the new job after | 25.0 to 25.9 s (median 14 s) | 0.86 to 0.92 s | 0.40 to 0.49 s | 0.42 to 0.57 s |
| stale work per miner and block | 13.5 s (22.6 %) | 0.56 s (0.93 %) | 0.00 s | 0.00 s |
| repeated work (duplicate source) | 0 of 5,084 jobs | 0 of 651 | 0 of 669 | 0 of 680 |
| pool CPU for 6 blocks | 39.4 s | 0.9 s | 0.7 s | 0.8 s |
| node CPU for 6 blocks | 183.3 s | 4.7 s | 3.6 s | 3.8 s |
| pool peak memory | 4,572 MB | 159 MB | 171 MB | 210 MB |

Why solo was expensive: every solo account has its own coinbase, so its own attestation. The pool asked the node for one `getblocktemplate` (7 MB of JSON) per account and block and then validated each candidate with a complete block proposal (7.6 MB, about 0.75 s of node time with a full block), one account after the other, and every candidate held its own copy of the 3,300 transactions. The change builds the accounts together with `getattestationbatch` (one call per 500 accounts, 62 to 65 ms at the node), shares one copy of the transactions, compares the locally rebuilt coinbase with the node's and lets the node validate `spot_check` candidates per call. Solo is now in the range of the pool modes; the remaining 0.9 s are the batch with 99 coinbases, their local rebuild and the 99 jobs.

### Money of the three modes (33 miners per mode)

Every share of a miner is a block on regtest: the pool never sets the share difficulty below 1e-9, the regtest network difficulty is 4.7e-10. The checks therefore run with blocks.

| Mode | What was checked | Result |
| --- | --- | --- |
| solo | 33 miners each find a block | every coinbase pays exactly the miner's address (one payout output, no fee output, at least the subsidy); the ledger holds 33 solo blocks; node has the block 21 ms (median), 140 ms (max) after the share |
| PPS | 66 shares from 33 miners | credit per share 131,535 lep = share difficulty / network difficulty x subsidy x 0.98; all 33 balances agree with the formula (deviation 2.8e-6); one payout transaction (4,529 WU, 34 outputs); transaction, ledger and miner wallets agree |
| PPLNS | 66 blocks by 33 miners | for each block the credits equal the window split, calculated again independently (largest deviation 1 lep, from the order of floating point sums in the pool); after 101 blocks one payout transaction (14,554 WU, 38 inputs, 34 outputs, 2,041,875,980 lep); transaction, ledger and wallets agree |

The first block of the PPLNS part holds no transactions: the solo and PPS blocks before it had taken the 6,000 payments, so the reward is the bare subsidy. Fees in the reward are covered by the solo blocks (the first one holds 3,315 transactions).

Payout transactions here are small because regtest coinbases are spent with normal signatures. A PPLNS payout from 38 coinbase outputs with PQ signatures would be about 300,000 WU, close to the limit of 400,000 WU per standard transaction (see the `ppool` section).

### Raw results, before the solo change (solo and PPLNS lines of the first run)

```
[photonpool solo] 99 miners connected and got a job: 22.0 s, 216 template calls to the node
[photonpool solo] new block 1: 329 template calls to the node, all 99 miners hold the new job after 25902 ms (median 14751 ms)
[photonpool solo] new block 2: 324 template calls to the node, all 99 miners hold the new job after 25567 ms (median 14898 ms)
[photonpool solo] new block 3: 322 template calls to the node, all 99 miners hold the new job after 25383 ms (median 14255 ms)
[photonpool solo] new block 4: 324 template calls to the node, all 99 miners hold the new job after 24972 ms (median 14085 ms)
[photonpool solo] new block 5: 328 template calls to the node, all 99 miners hold the new job after 25305 ms (median 14279 ms)
[photonpool solo] new block 6: 322 template calls to the node, all 99 miners hold the new job after 24852 ms (median 14091 ms)
[photonpool solo] probe shares during the 6 blocks: 13096 shares, 8040 stale, 0 duplicate, answers {"Low difficulty share": 5056, "Stale share": 8040}
[photonpool solo] stale work per miner and block: 13.54 s (of a 60 s block interval: 22.56 %)
[photonpool solo] jobs that repeat earlier work of the same miner: 0 of 5084
[photonpool solo] CPU for the 6 blocks: pool 39.4 s, node 183.3 s
[photonpool solo] pool peak memory: 4572 MB
[photonpool pplns] 99 miners connected and got a job: 1.0 s, 9 template calls to the node
[photonpool pplns] new block 1: 8 template calls to the node, all 99 miners hold the new job after 346 ms (median 345 ms)
[photonpool pplns] new block 2: 12 template calls to the node, all 99 miners hold the new job after 515 ms (median 513 ms)
[photonpool pplns] new block 3: 13 template calls to the node, all 99 miners hold the new job after 597 ms (median 596 ms)
[photonpool pplns] new block 4: 13 template calls to the node, all 99 miners hold the new job after 780 ms (median 779 ms)
[photonpool pplns] new block 5: 11 template calls to the node, all 99 miners hold the new job after 527 ms (median 526 ms)
[photonpool pplns] new block 6: 14 template calls to the node, all 99 miners hold the new job after 612 ms (median 611 ms)
[photonpool pplns] probe shares during the 6 blocks: 471 shares, 0 stale, 0 duplicate, answers {"Low difficulty share": 471}
[photonpool pplns] stale work per miner and block: 0.00 s (of a 60 s block interval: 0.00 %)
[photonpool pplns] jobs that repeat earlier work of the same miner: 0 of 664
[photonpool pplns] CPU for the 6 blocks: pool 1.2 s, node 7.1 s
[photonpool pplns] pool peak memory: 4758 MB
```

### Raw results, after the solo change

```
pool address: rbe1q4qmce0e6z8xt33zmj47dfx4srtt6v68rkd6ayu
PQ-sized payment: 8708 WU
mixed mempool: 6000 transactions (3000 normal, 3000 PQ-sized), 6.84 MB, accepted 55 tx/s
relay of the mixed mempool: 336.2 s
getblocktemplate with the mixed mempool: 122 ms, 6.74 MB of JSON, 3315 transactions, 3988020 WU
pool wallet before the run: 10.00000000 ELEK spendable
[photonpool solo] 99 miners connected and got a job: 1.5 s, 12 template calls to the node
[photonpool solo] new block 1: 8 template calls to the node, all 99 miners hold the new job after 915 ms (median 914 ms)
[photonpool solo] new block 2: 8 template calls to the node, all 99 miners hold the new job after 898 ms (median 896 ms)
[photonpool solo] new block 3: 8 template calls to the node, all 99 miners hold the new job after 899 ms (median 898 ms)
[photonpool solo] new block 4: 8 template calls to the node, all 99 miners hold the new job after 904 ms (median 902 ms)
[photonpool solo] new block 5: 8 template calls to the node, all 99 miners hold the new job after 859 ms (median 858 ms)
[photonpool solo] new block 6: 8 template calls to the node, all 99 miners hold the new job after 897 ms (median 895 ms)
[photonpool solo] probe shares during the 6 blocks: 629 shares, 331 stale, 0 duplicate, answers {"Low difficulty share": 298, "Stale share": 331}
[photonpool solo] stale work per miner and block: 0.56 s (of a 60 s block interval: 0.93 %)
[photonpool solo] jobs that repeat earlier work of the same miner: 0 of 651
[photonpool solo] CPU for the 6 blocks: pool 0.9 s, node 4.7 s
[photonpool solo] pool peak memory: 159 MB
[photonpool pplns] 99 miners connected and got a job: 1.0 s, 0 template calls to the node
[photonpool pplns] new block 1: 6 template calls to the node, all 99 miners hold the new job after 403 ms (median 402 ms)
[photonpool pplns] new block 2: 6 template calls to the node, all 99 miners hold the new job after 457 ms (median 455 ms)
[photonpool pplns] new block 3: 6 template calls to the node, all 99 miners hold the new job after 398 ms (median 396 ms)
[photonpool pplns] new block 4: 7 template calls to the node, all 99 miners hold the new job after 432 ms (median 431 ms)
[photonpool pplns] new block 5: 6 template calls to the node, all 99 miners hold the new job after 485 ms (median 483 ms)
[photonpool pplns] new block 6: 6 template calls to the node, all 99 miners hold the new job after 472 ms (median 470 ms)
[photonpool pplns] probe shares during the 6 blocks: 383 shares, 1 stale, 0 duplicate, answers {"Low difficulty share": 382, "Stale share": 1}
[photonpool pplns] stale work per miner and block: 0.00 s (of a 60 s block interval: 0.00 %)
[photonpool pplns] jobs that repeat earlier work of the same miner: 0 of 669
[photonpool pplns] CPU for the 6 blocks: pool 0.7 s, node 3.6 s
[photonpool pplns] pool peak memory: 171 MB
[photonpool pps] 99 miners connected and got a job: 1.0 s, 2 template calls to the node
[photonpool pps] new block 1: 5 template calls to the node, all 99 miners hold the new job after 431 ms (median 429 ms)
[photonpool pps] new block 2: 7 template calls to the node, all 99 miners hold the new job after 422 ms (median 420 ms)
[photonpool pps] new block 3: 6 template calls to the node, all 99 miners hold the new job after 512 ms (median 510 ms)
[photonpool pps] new block 4: 6 template calls to the node, all 99 miners hold the new job after 570 ms (median 569 ms)
[photonpool pps] new block 5: 6 template calls to the node, all 99 miners hold the new job after 447 ms (median 446 ms)
[photonpool pps] new block 6: 6 template calls to the node, all 99 miners hold the new job after 448 ms (median 447 ms)
[photonpool pps] probe shares during the 6 blocks: 406 shares, 1 stale, 0 duplicate, answers {"Low difficulty share": 405, "Stale share": 1}
[photonpool pps] stale work per miner and block: 0.00 s (of a 60 s block interval: 0.00 %)
[photonpool pps] jobs that repeat earlier work of the same miner: 0 of 680
[photonpool pps] CPU for the 6 blocks: pool 0.8 s, node 3.8 s
[photonpool pps] pool peak memory: 210 MB
network difficulty on regtest: 4.657e-10
[photonpool solo] blocks found: 33; submit to block in the node: median 21 ms, max 140 ms; each coinbase pays the miner directly (subsidy 125000000 lep, no fee output)
[photonpool pps] shares: 66 valid shares from 33 miners (each was also a block, which goes to the pool treasury)
[photonpool pps] credit per share: 131535 lep (share difficulty / network difficulty x subsidy x 0.98, at most a whole block); the 33 balances agree with the formula, largest deviation 2.77e-06
payout transaction: 4529 WU, 1 inputs, 34 outputs
[photonpool pps] payout: 33 miners, 5261400 lep in one transaction; transaction, ledger and wallets agree
[photonpool pplns] first block: 0 transactions, reward 31250000 lep, node has it 21 ms after the share
[photonpool pplns] blocks: 66 blocks by 33 miners; for every block the credits equal the window split of the shares, calculated again independently (largest deviation 1 lep, from the order of floating point sums)
payout transaction: 14554 WU, 38 inputs, 34 outputs
[photonpool pplns] payout: 33 miners, 2041875980 lep after maturity; transaction, ledger and wallets agree
photonpool peak memory over the money run: 213 MB
```

## Pool `pool` (solo)

Repository: [kutlusoy/elektron-net-pool](https://github.com/kutlusoy/elektron-net-pool), branch `DOAPQ`. Solo only: every miner has its own coinbase that pays the miner's address directly, so every miner needs its own attestation. "Before" is the pool as it was, one `getblocktemplate` per miner and block (`BATCH_WINDOW_MS=0`); "after" is `acbf6ad` with `getattestationbatch` (one batch call at a time). 99 simulated miners with 99 different addresses, the same mempool of 6,000 mixed transactions, 6 blocks. Test: `POOL=pool POOL_DIR=... PPOOL_DIR=... PQ_TXS=3000 MINERS=99 ROUNDS=6 python3 test/functional/mining_pool_pq_mixed_load.py`.

| | one `getblocktemplate` per miner | one `getattestationbatch` call |
| --- | --- | --- |
| calls to the node per block | 173 to 366 | 1 |
| all miners hold the new job after | 25.7 to 85.8 s (median 11 to 39 s) | 0.30 to 0.72 s |
| stale work per miner and block | 20.8 s (34.7 %) | 0.14 s (0.23 %) |
| jobs that repeat earlier work | 25 of 14,527 | 0 of 626 |
| pool CPU for 6 blocks | 472.9 s | 1.5 s |
| node CPU for 6 blocks | 131.4 s | 0.9 s |
| pool peak memory | 4,629 MB | 365 MB |

Money: 99 miners each find a block through the pool; each coinbase has exactly one payout output, the address of the miner that found it, and the node accepts the block. The node has the block 21 ms (median), 167 ms (max) after the share. This also proves that the coinbase the pool builds from the batch answer is the one the node attests.

What was changed in the pool:

- The templates of all miners that ask within 20 ms (`BATCH_WINDOW_MS`) come from one `getattestationbatch` call (500 addresses per call). The node serves at most two batch calls at a time, so the pool runs one at a time; miners that ask meanwhile are served together by the next call. A busy node is asked again after 50 ms; an older node or one that is still syncing is asked one address at a time for 60 s.
- Miners with the same address share one template (`TEMPLATE_SHARE_MS`), as in `ppool`.
- The decoded transactions and the Merkle data are computed once per batch and shared by all addresses.
- A defect that existed before: the first template of a new block removed the jobs and templates of all other addresses, so their miners got "Job Template not found" until the next refresh. Only a new height clears them now.
- The RPC error behind an HTTP 500 was hidden by the HTTP client; it is read now (the pool needs it to see "busy").
- The old specs of the jobs service and the found-block test were outdated; they are repaired, new tests cover batching, the single call at a time, the busy retry, the fallback and the shared decoding (83 tests).

### Raw results, before (one `getblocktemplate` per miner)

```
[pool solo, one getblocktemplate per miner] 99 miners connected and got a job: 14.5 s, 99 template calls to the node
[pool solo, one getblocktemplate per miner] new block 1: 198 template calls to the node, all 99 miners hold the new job after 25654 ms (median 11244 ms)
[pool solo, one getblocktemplate per miner] new block 2: 198 template calls to the node, all 99 miners hold the new job after 46879 ms (median 32467 ms)
[pool solo, one getblocktemplate per miner] new block 3: 173 template calls to the node, all 99 miners hold the new job after 29713 ms (median 20487 ms)
[pool solo, one getblocktemplate per miner] new block 4: 228 template calls to the node, all 99 miners hold the new job after 37966 ms (median 28292 ms)
[pool solo, one getblocktemplate per miner] new block 5: 366 template calls to the node, all 99 miners hold the new job after 85766 ms (median 38622 ms)
[pool solo, one getblocktemplate per miner] new block 6: 198 template calls to the node, all 99 miners hold the new job after 34693 ms (median 27609 ms)
[pool solo, one getblocktemplate per miner] probe shares during the 6 blocks: 26126 shares, 12381 stale, 0 duplicate, answers {"Difficulty too low": 13745, "Job not found": 3929, "Job Template not found": 8452}
[pool solo, one getblocktemplate per miner] stale work per miner and block: 20.84 s (of a 60 s block interval: 34.74 %)
[pool solo, one getblocktemplate per miner] jobs that repeat earlier work of the same miner: 25 of 14527
[pool solo, one getblocktemplate per miner] CPU for the 6 blocks: pool 472.9 s, node 131.4 s
[pool solo, one getblocktemplate per miner] pool peak memory: 4629 MB
```

### Raw results, after (one `getattestationbatch` call)

```
pool address: rbe1qhpew2v8jdheaxaemga42agfqte9zr6jsdvavek
PQ-sized payment: 8708 WU
mixed mempool: 6000 transactions (3000 normal, 3000 PQ-sized), 6.84 MB, accepted 51 tx/s
relay of the mixed mempool: 237.9 s
getblocktemplate with the mixed mempool: 125 ms, 6.74 MB of JSON, 3315 transactions, 3988020 WU
[pool solo, one getattestationbatch call] 99 miners connected and got a job: 1.5 s, 4 template calls to the node
[pool solo, one getattestationbatch call] new block 1: 1 template calls to the node, all 99 miners hold the new job after 716 ms (median 686 ms)
[pool solo, one getattestationbatch call] new block 2: 1 template calls to the node, all 99 miners hold the new job after 335 ms (median 306 ms)
[pool solo, one getattestationbatch call] new block 3: 1 template calls to the node, all 99 miners hold the new job after 380 ms (median 351 ms)
[pool solo, one getattestationbatch call] new block 4: 1 template calls to the node, all 99 miners hold the new job after 456 ms (median 420 ms)
[pool solo, one getattestationbatch call] new block 5: 1 template calls to the node, all 99 miners hold the new job after 302 ms (median 267 ms)
[pool solo, one getattestationbatch call] new block 6: 1 template calls to the node, all 99 miners hold the new job after 401 ms (median 319 ms)
[pool solo, one getattestationbatch call] probe shares during the 6 blocks: 354 shares, 81 stale, 0 duplicate, answers {"Difficulty too low": 273, "Job not found": 81}
[pool solo, one getattestationbatch call] stale work per miner and block: 0.14 s (of a 60 s block interval: 0.23 %)
[pool solo, one getattestationbatch call] jobs that repeat earlier work of the same miner: 0 of 626
[pool solo, one getattestationbatch call] CPU for the 6 blocks: pool 1.5 s, node 0.9 s
[pool solo, one getattestationbatch call] pool peak memory: 365 MB
[pool solo] blocks found: 99; submit to block in the node: median 21 ms, max 167 ms; each coinbase pays the miner directly (one payout output)
pool solo peak memory over the money run: 420 MB
```

## Payout that needs more coins than one transaction takes (`ppool` and `photonpool`)

Repositories: [kutlusoy/elektron-net-ppool](https://github.com/kutlusoy/elektron-net-ppool) (`00e9b39`) and [kutlusoy/elektron-net-photonpool](https://github.com/kutlusoy/elektron-net-photonpool) (`888879d`), branch `DOAPQ`. `pool` (solo) pays no one. Test: `test/functional/mining_pool_payout_weight.py` (`PPOOL_DIR=...`, or `POOL=photonpool PHOTON_DIR=...`).

The node refuses a transaction above the standard weight of 400,000 WU: about 1,470 inputs with normal signatures, 48 with post-quantum signatures (about 8,060 WU per input). A pool wallet that holds coinbase outputs of 5 coins needs 100 inputs for 500 coins. Before this change both pools sent every payout in one transaction: the node refused it, the pool kept the rows pending and tried the same payout again in every cycle.

The signatures of this chain are still normal ones, so the test makes the pool hit the same limit at its normal size: the pool wallet holds 3,360 coins of 0.01, 40 miners are owed 24 coins in total (about 2,400 inputs).

| | `ppool` | `photonpool` |
| --- | --- | --- |
| payout | 2 transactions, 20 miners and 12 coins each | 2 transactions, 20 miners and 12 coins each |
| size of each transaction | 328,382 and 328,389 WU, 1,202 inputs, 21 outputs | 328,118 and 328,119 WU, 1,201 inputs, 21 outputs |
| every miner paid exactly once | yes, 40 x 0.6 coins | yes, 40 x 0.6 coins |
| ledger, transactions, miner wallets | agree | agree |
| consolidation (above 300 coins, batch 800) | 1 transaction merged 800 coins: 958 coins, now 158 | 1 transaction merged 800 coins: 960 coins, now 161 |

How it works: the pool takes the answer of the wallet (it counts the real inputs, so no weight model is needed). A payout the wallet refuses for its weight is split into two groups of about the same total, each is sent on its own, recursively. An account that alone needs more coins than fit stays pending and the coins are merged at once. Above `PAYOUT_CONSOLIDATE_ABOVE_COINS` (`ppool`) or `payout.consolidate_above_coins` (`photonpool`), default 200, the smallest coins are merged with `sendall` and exactly these inputs, 100 at a time, halved while the node says the transaction is too big, at most 3 transactions per payout cycle.

With post-quantum signatures the same code splits at 48 inputs: a payout of 500 coins from 100 coinbase outputs needs 3 transactions, or one merge into larger coins beforehand and then one small payout. This is calculated from the weight of a PQ input; the wallet cannot sign post-quantum inputs yet, so it is not measured. The standard weight limit stays at 400,000 WU (decision of the maintainer: transactions without post-quantum signatures continue next to the PQ ones, so it is not urgent).

## Complete re-run against the validated node (December 7, 2026): three pools, three transaction mixes, 100 to 1,000 miners

All three pools were run again against the node after the reindex fix and the miner test fixes, with every pool in its production path: `getattestationbatch` for `pool` and the solo mode of `photonpool`, one shared template per block for `ppool` and for the PPLNS and PPS modes of `photonpool`. The comparison without batching or sharing is not measured here any more (see the earlier sections for it).

- Node: `elektron-net`, branch `DOAPQ`, commit `491a849`. No consensus code was changed for these runs: the test builds every block through the pool and the node validates it with its normal rules (UTXO attestation, weight, signatures). Every run mined and accepted its blocks, and every payout was checked against the chain.
- Pools: `ppool` `64b35cf`, `pool` `f016e7e`, `photonpool` `d4bb809`.
- Test: `test/functional/mining_pool_pq_mixed_load.py` with `MIX=normal|mixed|pq`, `MINERS=100|300|1000`, `PQ_TXS` of each kind (300, 600, 1,000). Mempool of "normal" runs: only P2WPKH payments, "PQ only": only PQ-sized payments (7.9 KB witness), "normal and PQ": the same number of both.
- 27 runs, all passed. Per run: every miner finds a block through the pool (at 1,000 miners `BLOCKS=300` of them for `ppool`, because every block credits every miner of the PPLNS window), the node accepts it, rewards mature, and the payout is compared with the ledger and the miner wallets (`ppool`: all batches, `photonpool`: PPLNS and PPS, solo: the coinbase pays the miner directly).
- Setup as above: one container with 4 cores, regtest, node, pool, simulated miners and test client on the same cores.

### Job distribution and stale work at a new block

New job = time from the block in the node until the last of the miners holds the job built on it. Stale work = the share of a 60 second block interval in which a miner still works on the old job (probe shares, one per miner and second). Duplicates are the shares the pool rejected as duplicate.

| Pool / mode | Transactions | Miners | Template of the node | New job at all miners (max of 3 blocks) | Stale work per block | Duplicates | Pool CPU, 3 blocks | Pool peak memory |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| ppool | normal only (300 normal) | 100 | 9 ms, 0.15 MB, 124,500 WU | 459 ms | 0.05 % | 0 | 0.3 s | 152 MB |
| ppool | normal only (600 normal) | 300 | 28 ms, 0.29 MB, 249,000 WU | 450 ms | 0.09 % | 0 | 0.7 s | 173 MB |
| ppool | normal only (1000 normal) | 1000 | 39 ms, 0.49 MB, 415,000 WU | 737 ms | 0.26 % | 0 | 1.7 s | 237 MB |
| ppool | normal and PQ (300 + 300 PQ) | 100 | 70 ms, 5.16 MB, 2,736,900 WU | 404 ms | 0.19 % | 0 | 0.7 s | 211 MB |
| ppool | normal and PQ (600 + 600 PQ) | 300 | 124 ms, 7.47 MB, 3,984,732 WU | 438 ms | 0.25 % | 0 | 0.9 s | 309 MB |
| ppool | normal and PQ (1000 + 1000 PQ) | 1000 | 155 ms, 7.35 MB, 3,985,280 WU | 2443 ms | 0.73 % | 0 | 5.6 s | 521 MB |
| ppool | PQ only (300 PQ) | 100 | 66 ms, 5.02 MB, 2,612,400 WU | 439 ms | 0.11 % | 0 | 0.6 s | 226 MB |
| ppool | PQ only (600 PQ) | 300 | 99 ms, 7.66 MB, 3,988,264 WU | 672 ms | 0.22 % | 0 | 1.0 s | 303 MB |
| ppool | PQ only (1000 PQ) | 1000 | 92 ms, 7.66 MB, 3,988,264 WU | 1028 ms | 0.44 % | 0 | 3.1 s | 422 MB |
| pool | normal only (300 normal) | 100 | 14 ms, 0.15 MB, 124,500 WU | 493 ms | 0.04 % | 0 | 0.3 s | 170 MB |
| pool | normal only (600 normal) | 300 | 33 ms, 0.29 MB, 249,000 WU | 471 ms | 0.12 % | 0 | 0.7 s | 234 MB |
| pool | normal only (1000 normal) | 1000 | 31 ms, 0.49 MB, 415,000 WU | 1175 ms | 0.35 % | 0 | 2.8 s | 396 MB |
| pool | normal and PQ (300 + 300 PQ) | 100 | 73 ms, 5.16 MB, 2,736,900 WU | 501 ms | 0.09 % | 0 | 0.4 s | 280 MB |
| pool | normal and PQ (600 + 600 PQ) | 300 | 104 ms, 7.47 MB, 3,984,732 WU | 835 ms | 0.27 % | 0 | 1.4 s | 392 MB |
| pool | normal and PQ (1000 + 1000 PQ) | 1000 | 135 ms, 7.35 MB, 3,985,280 WU | 1933 ms | 0.67 % | 0 | 5.1 s | 628 MB |
| pool | PQ only (300 PQ) | 100 | 68 ms, 5.02 MB, 2,612,400 WU | 402 ms | 0.11 % | 0 | 0.4 s | 299 MB |
| pool | PQ only (600 PQ) | 300 | 92 ms, 7.66 MB, 3,988,264 WU | 522 ms | 0.22 % | 0 | 1.1 s | 399 MB |
| pool | PQ only (1000 PQ) | 1000 | 96 ms, 7.66 MB, 3,988,264 WU | 1514 ms | 0.77 % | 0 | 4.1 s | 935 MB |
| photonpool solo | normal only (300 normal) | 100 | 13 ms, 0.15 MB, 124,500 WU | 155 ms | 0.09 % | 0 | 0.0 s | 15 MB |
| photonpool pplns | normal only (300 normal) | 100 | 13 ms, 0.15 MB, 124,500 WU | 119 ms | 0.01 % | 0 | 0.0 s | 16 MB |
| photonpool pps | normal only (300 normal) | 100 | 13 ms, 0.15 MB, 124,500 WU | 115 ms | 0.01 % | 0 | 0.0 s | 17 MB |
| photonpool solo | normal only (600 normal) | 300 | 22 ms, 0.29 MB, 249,000 WU | 234 ms | 0.18 % | 0 | 0.1 s | 23 MB |
| photonpool pplns | normal only (600 normal) | 300 | 22 ms, 0.29 MB, 249,000 WU | 190 ms | 0.01 % | 0 | 0.1 s | 24 MB |
| photonpool pps | normal only (600 normal) | 300 | 22 ms, 0.29 MB, 249,000 WU | 156 ms | 0.00 % | 0 | 0.1 s | 26 MB |
| photonpool solo | normal only (1000 normal) | 1000 | 32 ms, 0.49 MB, 415,000 WU | 620 ms | 0.70 % | 0 | 0.3 s | 46 MB |
| photonpool pplns | normal only (1000 normal) | 1000 | 32 ms, 0.49 MB, 415,000 WU | 266 ms | 0.01 % | 0 | 0.2 s | 51 MB |
| photonpool pps | normal only (1000 normal) | 1000 | 32 ms, 0.49 MB, 415,000 WU | 241 ms | 0.01 % | 0 | 0.2 s | 51 MB |
| photonpool solo | normal and PQ (300 + 300 PQ) | 100 | 77 ms, 5.16 MB, 2,736,900 WU | 865 ms | 0.83 % | 0 | 0.5 s | 110 MB |
| photonpool pplns | normal and PQ (300 + 300 PQ) | 100 | 77 ms, 5.16 MB, 2,736,900 WU | 442 ms | 0.01 % | 0 | 0.4 s | 128 MB |
| photonpool pps | normal and PQ (300 + 300 PQ) | 100 | 77 ms, 5.16 MB, 2,736,900 WU | 326 ms | 0.00 % | 0 | 0.3 s | 130 MB |
| photonpool solo | normal and PQ (600 + 600 PQ) | 300 | 102 ms, 7.47 MB, 3,984,732 WU | 1029 ms | 1.02 % | 0 | 0.7 s | 197 MB |
| photonpool pplns | normal and PQ (600 + 600 PQ) | 300 | 102 ms, 7.47 MB, 3,984,732 WU | 712 ms | 0.01 % | 0 | 0.6 s | 206 MB |
| photonpool pps | normal and PQ (600 + 600 PQ) | 300 | 102 ms, 7.47 MB, 3,984,732 WU | 647 ms | 0.01 % | 0 | 0.5 s | 206 MB |
| photonpool solo | normal and PQ (1000 + 1000 PQ) | 1000 | 122 ms, 7.35 MB, 3,985,280 WU | 1857 ms | 2.26 % | 0 | 1.1 s | 183 MB |
| photonpool pplns | normal and PQ (1000 + 1000 PQ) | 1000 | 122 ms, 7.35 MB, 3,985,280 WU | 732 ms | 0.02 % | 0 | 0.6 s | 203 MB |
| photonpool pps | normal and PQ (1000 + 1000 PQ) | 1000 | 122 ms, 7.35 MB, 3,985,280 WU | 780 ms | 0.01 % | 0 | 0.7 s | 216 MB |
| photonpool solo | PQ only (300 PQ) | 100 | 67 ms, 5.02 MB, 2,612,400 WU | 677 ms | 0.54 % | 0 | 0.5 s | 95 MB |
| photonpool pplns | PQ only (300 PQ) | 100 | 67 ms, 5.02 MB, 2,612,400 WU | 395 ms | 0.00 % | 0 | 0.3 s | 111 MB |
| photonpool pps | PQ only (300 PQ) | 100 | 67 ms, 5.02 MB, 2,612,400 WU | 571 ms | 0.00 % | 0 | 0.5 s | 115 MB |
| photonpool solo | PQ only (600 PQ) | 300 | 100 ms, 7.66 MB, 3,988,264 WU | 1153 ms | 1.11 % | 0 | 0.7 s | 183 MB |
| photonpool pplns | PQ only (600 PQ) | 300 | 100 ms, 7.66 MB, 3,988,264 WU | 635 ms | 0.00 % | 0 | 0.6 s | 199 MB |
| photonpool pps | PQ only (600 PQ) | 300 | 100 ms, 7.66 MB, 3,988,264 WU | 769 ms | 0.00 % | 0 | 0.7 s | 199 MB |
| photonpool solo | PQ only (1000 PQ) | 1000 | 97 ms, 7.66 MB, 3,988,264 WU | 2162 ms | 2.35 % | 0 | 1.3 s | 210 MB |
| photonpool pplns | PQ only (1000 PQ) | 1000 | 97 ms, 7.66 MB, 3,988,264 WU | 678 ms | 0.01 % | 0 | 0.7 s | 234 MB |
| photonpool pps | PQ only (1000 PQ) | 1000 | 97 ms, 7.66 MB, 3,988,264 WU | 696 ms | 0.01 % | 0 | 0.7 s | 234 MB |

Reading:

- Duplicate shares: none in any of the runs.
- `photonpool` in PPLNS and PPS mode has the least stale work (at most 0.02 %), in every mix and with 1,000 miners, because all miners share one template.
- Solo mode (one coinbase per miner, so one template per miner) costs the most: up to 2.35 % stale work and 2.2 s until all 1,000 miners hold the new job. The node builds 1,000 templates for a block of 4,000,000 WU, which dominates. `pool` (also solo) has 0.77 % and 1.9 s at 1,000 miners with a full block; `ppool` (one template) 0.73 %.
- With a full PQ block (about 7.5 MB of JSON per template) the node needs 66 to 155 ms for a template and the pools hold between 200 and 930 MB of memory at 1,000 miners.
- Payout of `ppool`: the pool pays what has matured when its scheduler runs, so the payout comes in several transactions (4 to 21 in these runs), all below 147,000 WU (limit 400,000). With 1,000 miners every one finding a block (500,500 ledger rows) the payout ledger needed more than 25 minutes to confirm; this is an extreme case, in operation one block credits the miners of one window.

### Hungry miners: a share every few milliseconds

A fast ASIC uses up a job quickly and sends many shares. The simulated miners send a share every 10 to 250 ms each, starting when all miners are connected and hold a job (`PROBE_MS`, `ROUNDS=5`). The rate is the total of all miners: about 3,700 shares per second for the TypeScript pools (`ppool`, `pool`) and 7,700 to 8,500 per second for `photonpool`. Mix: normal and PQ transactions. The shares are too weak to be blocks, so the test measures what share handling costs.

| Pool / mode | Miners | Share every | Shares per second | Shares stale | Stale work per block | Duplicates | New job at all miners (max of 5 blocks) | Pool CPU, 5 blocks | Pool peak memory |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ppool | 100 | 25 ms | 3808 | 17.95 % | 0.16 % | 0 | 720 ms | 2.8 s | 306 MB |
| ppool | 300 | 80 ms | 3648 | 9.59 % | 0.37 % | 0 | 4910 ms | 12.5 s | 372 MB |
| ppool | 1000 | 250 ms | 3933 | 7.90 % | 3.99 % | 0 | 49431 ms | 160.5 s | 723 MB |
| pool | 100 | 25 ms | 3714 | 13.73 % | 0.15 % | 0 | 826 ms | 3.8 s | 353 MB |
| pool | 300 | 80 ms | 3554 | 15.05 % | 0.29 % | 0 | 2084 ms | 6.7 s | 621 MB |
| pool | 1000 | 250 ms | 3963 | 14.06 % | 13.40 % | 0 | 86573 ms | 298.6 s | 931 MB |
| photonpool solo | 100 | 10 ms | 7922 | 48.91 % | 0.62 % | 0 | 859 ms | 1.1 s | 122 MB |
| photonpool pplns | 100 | 10 ms | 7732 | 1.14 % | 0.01 % | 0 | 424 ms | 0.8 s | 132 MB |
| photonpool pps | 100 | 10 ms | 7665 | 1.18 % | 0.01 % | 0 | 484 ms | 1.1 s | 134 MB |
| photonpool solo | 300 | 30 ms | 8184 | 53.84 % | 0.91 % | 0 | 1142 ms | 1.7 s | 203 MB |
| photonpool pplns | 300 | 30 ms | 7921 | 1.73 % | 0.02 % | 0 | 799 ms | 1.4 s | 223 MB |
| photonpool pps | 300 | 30 ms | 7935 | 1.02 % | 0.01 % | 0 | 829 ms | 1.6 s | 241 MB |
| photonpool solo | 1000 | 100 ms | 8508 | 70.50 % | 2.18 % | 0 | 2292 ms | 3.2 s | 222 MB |
| photonpool pplns | 1000 | 100 ms | 8088 | 2.38 % | 0.03 % | 0 | 838 ms | 1.8 s | 244 MB |
| photonpool pps | 1000 | 100 ms | 8445 | 1.71 % | 0.02 % | 0 | 852 ms | 1.6 s | 244 MB |

Reading:

- No duplicate share in any run.
- `photonpool` keeps up at 8,500 shares per second with 1,000 miners: PPLNS and PPS 0.02 to 0.03 % stale work and about 0.85 s until all miners hold the new job. Solo mode is the weakest again (2.18 %, 2.3 s).
- `ppool` and `pool` are fine up to 300 miners at about 3,700 shares per second (stale work 0.16 to 0.37 %), but not with 1,000 hungry miners: the new job takes 49 s (`ppool`) and 87 s (`pool`) to reach all miners, stale work is 4.0 % and 13.4 %, and the pool process uses 160 s and 299 s of CPU for 5 blocks. Share handling and job distribution compete for the one thread of the TypeScript pools. At about 8,000 shares per second with only 100 miners (a share every 10 ms each) `ppool` needed 80 s for the new job of the first block and the run did not finish; `pool` did not finish either. This is the open optimization for `ppool` and `pool`: handle the new job before the shares of the old one, and spread share validation over worker threads.
- Real ASICs send far fewer shares than this because the pool raises the share difficulty (vardiff) until a miner sends one share every few seconds. The rates above are the upper limit of what a pool can take, not what one pool has to take in operation.

### Several inputs: payout of more coins than one transaction takes

`test/functional/mining_pool_payout_weight.py`: the pool wallet holds 3,360 coins of 0.01 and owes 40 miners 24 coins in total, which needs about 2,400 inputs, more than one standard transaction takes (about 1,470 inputs with normal signatures, 48 with PQ signatures).

| Pool | Transactions | Inputs and outputs | Weight | Result |
| --- | ---: | --- | ---: | --- |
| `ppool` | 2 (20 miners each) | 1,202 inputs, 21 outputs each | 328,386 and 328,387 WU | every miner paid once, ledger, chain and wallets agree; consolidation merged 800 coins in 1 transaction (958 coins to 158) |
| `photonpool` | 2 (20 miners each) | 1,201 inputs, 21 outputs each | 328,116 and 328,113 WU | every miner paid once, ledger, chain and wallets agree; consolidation merged 800 coins in 1 transaction (960 coins to 161) |

Both transactions of each pool are standard (limit 400,000 WU). With the 8 KB witness of a PQ signature the same payout needs about 48 inputs per transaction; the split and the consolidation are the same code path, only the limit that triggers them differs.

### What was found and fixed during these runs

- `pool` and `ppool`: a pool with hundreds of miners and no shared template asked the node for hundreds of templates at once, the node refused part of them with HTTP 503, and the miners stayed without a job. The pools now keep at most `TEMPLATE_RPC_CONCURRENCY` (8) calls in flight and ask again on 503.
- Test fixes, no pool problem: payouts of `ppool` in several batches, the PPS balance with shares of different difficulty and across a halving of the regtest subsidy (every 150 blocks), the solo subsidy check across a halving, waiting for all payout items.

## Limits of these results

- Regtest, one machine. No network latency and no real ASIC hardware. The simulated miners send no work; shares carry random nonces. Block propagation between several nodes is not part of this test.
- The PQ-sized payments carry a standard P2WSH witness of the size of a PQ spend, not a PQ signature. The cost of verifying real signatures is in `guideline-pq-benchmarks.md`.
- The three pools are measured the same way (same node, same mempool, same simulated miners); each section says which commit was measured.
- Both pools are measured with 99 to 100 simulated miners that send no work. A real farm sends many more shares and has real links; the numbers show the cost of the pool and node side per block change.
